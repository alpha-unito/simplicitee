"""Base image download, growing, shrinking, and per-TEE baking."""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
import urllib.request
from logging import Logger

from simplicitee.commands.setup import devices
from simplicitee.utils import get_logger, paths
from simplicitee.utils.exception import SimpliciTEEError
from simplicitee.utils.paths import require_tools
from simplicitee.utils.ssh import execute_local_command

log = get_logger("simplicitee", level=logging.INFO)

_NBD_DEVICE = "/dev/nbd1"
_DEFAULT_IMAGE_URL = (
    "https://cloud-images.ubuntu.com/plucky/current/plucky-server-cloudimg-amd64.img"
)


def _grow_e2fs(device: str, logger: Logger | None = None) -> None:
    """Run e2fsck + resize2fs, preferring host tools then a container.

    ``e2fsck -y`` exits 0 when the filesystem is clean and 1 when errors were
    corrected, so both are treated as success before resizing. If the host
    e2fsprogs is too old to understand the ext4 features, fall back to a
    container with a newer e2fsprogs (mirroring the original bash).
    """
    host_result = execute_local_command(
        ["e2fsck", "-f", "-y", device], check=False, capture_output=True, logger=logger
    )
    if host_result.returncode in (0, 1):
        execute_local_command(["resize2fs", device], logger=logger)
        log.info("Host e2fsprogs succeeded")
        return

    message = (host_result.stderr or host_result.stdout or b"").decode().lower()
    if "unsupported feature" not in message and "get a newer version" not in message:
        raise SimpliciTEEError(f"e2fsck/resize2fs failed on host: {message}")

    log.warning("Using ubuntu:24.04 for newer e2fsprogs to handle modern ext4 features")
    container_script = (
        "apt-get update >/dev/null && "
        "apt-get install -y e2fsprogs >/dev/null && "
        f"e2fsck -f -y {device}; "
        f'rc=$?; [ "$rc" -le 1 ] && resize2fs {device}'
    )
    execute_local_command(
        [
            "docker",
            "run",
            "--rm",
            "--privileged",
            "--pid=host",
            "-v",
            "/dev:/dev",
            "ubuntu:24.04",
            "bash",
            "-lc",
            container_script,
        ],
        logger=logger,
    )


def clean_base() -> None:
    """Remove the downloaded base cloud image."""
    base = paths.get_image_path()
    log.info("Cleaning up base cloud image at %s", base)
    if os.path.isfile(base):
        os.remove(base)


def fetch(url: str | None = None) -> None:
    """Download the base Ubuntu cloud image if it is not already present."""
    image_url = url or _DEFAULT_IMAGE_URL
    output = paths.get_image_path()
    os.makedirs(os.path.dirname(output), exist_ok=True)
    if os.path.isfile(output):
        log.info("Image already exists: %s", output)
        return
    log.info("Downloading cloud image from %s", image_url)
    urllib.request.urlretrieve(image_url, output)
    log.info("Downloaded cloud image to %s", output)


def grow(size_gb: int | None = None) -> None:
    """Resize the base cloud image to ``size_gb`` GB and grow its partition."""
    require_tools("qemu-img", "qemu-nbd", "fdisk", "growpart", "e2fsck", "resize2fs")

    image = paths.get_image_path()
    if not os.path.isfile(image):
        raise SimpliciTEEError(
            f"Base image not found at {image}. Run `stee image fetch` first."
        )
    target_size = size_gb if size_gb else 30

    log.info("Resizing image container to %dG", target_size)
    execute_local_command(["qemu-img", "resize", image, f"{target_size}G"], logger=log)

    try:
        devices.prepare_attach(_NBD_DEVICE, image, logger=log)
        partitions = devices.parse_fdisk_partitions(
            devices.run_fdisk(_NBD_DEVICE, logger=log), _NBD_DEVICE
        )
        log.info("Root partition: %s", partitions.root)

        partition_number = devices.root_partition_number(partitions.root, _NBD_DEVICE)
        log.info("Growing partition %sp%d with growpart", _NBD_DEVICE, partition_number)
        execute_local_command(
            ["growpart", _NBD_DEVICE, str(partition_number)], logger=log
        )
        execute_local_command(["partprobe", _NBD_DEVICE], check=False, logger=log)

        fstype = partitions.root_fstype or ""
        if fstype in ("ext4", ""):
            log.info("Running e2fsck + resize2fs on %s", partitions.root)
            _grow_e2fs(partitions.root, logger=log)
        elif fstype in ("xfs", "btrfs"):
            log.warning(
                "%s cannot be grown offline. The partition was expanded but you "
                "must grow the filesystem inside the guest after first boot.",
                fstype,
            )
        else:
            log.warning("Unknown FS '%s'. Partition expanded; skip FS grow.", fstype)
        log.info(
            "Final image container ready at %s (container: %dG)", image, target_size
        )
    finally:
        devices.detach_local(_NBD_DEVICE, logger=log)


def shrink(tee: str) -> None:
    """Shrink the baked image for the given TEE (zero free space + compress)."""
    require_tools("qemu-nbd", "qemu-img", "zerofree")

    target = paths.get_image_tee_path(tee)
    if not os.path.isfile(target):
        raise SimpliciTEEError(
            f"Output file {target} does not exist. Run 'stee image bake' first."
        )

    mount_paths: list[str] = []
    mount_root = ""
    try:
        devices.prepare_attach(_NBD_DEVICE, target, logger=log)
        partitions = devices.parse_fdisk_partitions(
            devices.run_fdisk(_NBD_DEVICE, logger=log), _NBD_DEVICE
        )
        fstype = partitions.root_fstype or ""
        if fstype.startswith("ext"):
            log.info("Zeroing free space on root partition (this may take a while)")
            execute_local_command(
                ["zerofree", "-v", partitions.root], logger=log, check=False
            )
        else:
            mount_root = tempfile.mkdtemp(prefix="simplicitee-shrink-")
            execute_local_command(["mount", partitions.root, mount_root], logger=log)
            mount_paths.append(mount_root)
            log.info("Writing zeros to free space")
            execute_local_command(
                [
                    "bash",
                    "-lc",
                    f"dd if=/dev/zero of={mount_root}/zerofile bs=1M status=progress",
                ],
                logger=log,
                check=False,
            )
            os.remove(os.path.join(mount_root, "zerofile"))
            os.sync()
        devices.detach_local(_NBD_DEVICE, logger=log)

        temp_output = f"{target}.tmp"
        log.info("Converting image with compression to reclaim space")
        execute_local_command(
            ["qemu-img", "convert", "-O", "qcow2", "-c", "-p", target, temp_output],
            logger=log,
        )
        shutil.move(temp_output, target)
        log.info("Image shrunk: %s", target)
    finally:
        if mount_paths:
            devices.unmount_all(mount_paths, logger=log)
            if mount_root:
                try:
                    os.rmdir(mount_root)
                except OSError:
                    pass
        devices.detach_local(_NBD_DEVICE, logger=log)
