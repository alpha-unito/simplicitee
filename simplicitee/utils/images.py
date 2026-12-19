"""Shared helpers for creating and preparing disk images."""

import os
import shlex
import time

from simplicitee.utils.ssh import execute_local_command


class ImageCleanup:
    """Context manager tearing down mounts, LUKS mappings and NBD devices."""

    def __init__(
        self,
        *,
        umount_paths=None,
        mappers=None,
        nbd_devices=None,
        rmdir_paths=None,
        logger=None,
    ) -> None:
        self.umount_paths = umount_paths or []
        self.mappers = mappers or []
        self.nbd_devices = nbd_devices or []
        self.rmdir_paths = rmdir_paths or []
        self.logger = logger

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.logger.info("Cleanup: unmounting filesystems and detaching devices...")
        safe_umount(*self.umount_paths, logger=self.logger)
        for mapper in self.mappers:
            safe_luks_close(mapper, logger=self.logger)
        for device in self.nbd_devices:
            try:
                execute_local_command(
                    ["qemu-nbd", "-d", device],
                    logger=self.logger,
                    check=False,
                    capture_output=True,
                )
            except OSError as e:
                self.logger.warning(
                    f"Cleanup: failed to detach NBD device {device}: {e}"
                )
        for path in self.rmdir_paths:
            try:
                if os.path.exists(path) and not is_mounted(path, logger=self.logger):
                    os.rmdir(path)
            except OSError as e:
                self.logger.warning(f"Cleanup: failed to remove directory {path}: {e}")


def attach_nbd(device: str, image: str, logger=None) -> None:
    """Load the NBD module and attach the image to the device (read-only)."""
    execute_local_command(
        [
            "bash",
            "-c",
            "; ".join(
                shlex.join(cmd)
                for cmd in (
                    ["modprobe", "nbd", "max_part=32"],
                    ["qemu-nbd", "-d", device],
                    ["qemu-nbd", "-c", device, image],
                )
            ),
        ],
        logger=logger,
    )
    time.sleep(2)


def create_qcow2(path: str, size: str, logger=None) -> None:
    """Create an empty qcow2 image of the given size."""
    execute_local_command(
        ["qemu-img", "create", "-f", "qcow2", path, size], logger=logger
    )


def generate_luks_key(path: str, logger=None) -> None:
    """Write a freshly generated 32-byte (256-bit) key with 0600 perms."""
    with open(path, "wb") as f:
        f.write(
            execute_local_command(
                ["head", "-c", "32", "/dev/urandom"], logger=logger, capture_output=True
            ).stdout
        )
    os.chmod(path, 0o600)


def get_filesystem_uuid(device: str, logger=None) -> str:
    """Return the filesystem UUID of a device."""
    result = execute_local_command(
        ["blkid", "-s", "UUID", "-o", "value", device],
        logger=logger,
        check=True,
    )
    return result.stdout.decode().strip()


def get_luks_uuid(drive: str, logger=None) -> str:
    """Return the LUKS header UUID of a drive."""
    result = execute_local_command(
        ["cryptsetup", "luksUUID", drive], logger=logger, check=True
    )
    return result.stdout.decode().strip()


def is_mounted(path: str, logger=None) -> bool:
    """Check if path is currently a mount point."""
    result = execute_local_command(
        ["mountpoint", "-q", path], logger=logger, check=False, capture_output=True
    )
    return result.returncode == 0


def mkfs_ext4(label: str, device: str, logger=None) -> None:
    """Create an ext4 filesystem on a device."""
    execute_local_command(["mkfs.ext4", "-L", label, device], logger=logger)


def prepare_luks_filesystem(
    device: str,
    mapper: str,
    key: str,
    label: str,
    *,
    integrity: bool = False,
    logger=None,
) -> None:
    """Format a device with LUKS, open it and create an ext4 filesystem."""
    luks_cmd = [
        "cryptsetup",
        "luksFormat",
        "--type",
        "luks2",
        "--cipher",
        "aes-xts-plain64",
        "--key-size",
        "256",
        "--batch-mode",
        "--sector-size",
        "4096",
    ]
    if integrity:
        luks_cmd.extend(["--integrity", "hmac-sha256"])
    execute_local_command([*luks_cmd, device, key], logger=logger)
    execute_local_command(
        ["cryptsetup", "open", device, mapper, "--key-file", key], logger=logger
    )
    mkfs_ext4(label, f"/dev/mapper/{mapper}", logger=logger)


def safe_luks_close(mapper: str, logger=None) -> None:
    """Close a LUKS mapping if it is currently open, ignoring errors."""
    try:
        if (
            execute_local_command(
                ["cryptsetup", "status", mapper],
                logger=logger,
                check=False,
                capture_output=True,
            ).returncode
            == 0
        ):
            execute_local_command(
                ["cryptsetup", "luksClose", mapper],
                logger=logger,
                check=False,
                capture_output=True,
            )
    except OSError as e:
        logger.warning(f"Cleanup: failed to close LUKS mapping {mapper}: {e}")


def safe_mount(
    *mounts: tuple[str, str], logger=None, bind=False, read_only=False
) -> None:
    """Mount several (src, dst) pairs in a single shell invocation."""
    if not mounts:
        return
    cmd = ["mount"]
    if bind:
        cmd.append("--bind")
    if read_only:
        cmd.extend(["-o", "ro"])
    execute_local_command(
        [
            "bash",
            "-c",
            " && ".join(shlex.join([*cmd, src, dst]) for src, dst in mounts),
        ],
        logger=logger,
    )


def safe_umount(*paths: str, logger=None) -> None:
    """Unmount all paths that are currently mounted."""
    try:
        if mounted := [p for p in paths if is_mounted(p, logger=logger)]:
            execute_local_command(
                ["umount", *mounted], logger=logger, check=False, capture_output=True
            )
    except OSError as e:
        logger.warning(f"Cleanup: failed to unmount {paths}: {e}")
