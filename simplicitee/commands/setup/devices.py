"""Block-device helpers for the SimpliciTEE setup image pipeline."""

from __future__ import annotations

import glob
import os
import shutil
import time
from logging import Logger
from typing import NamedTuple

from simplicitee.utils import images
from simplicitee.utils.ssh import execute_local_command


class Partitions(NamedTuple):
    """The root and EFI partitions identified on a device."""

    root: str
    esp: str | None
    root_fstype: str


def _blkid_type(device: str) -> str:
    """Return the filesystem type of a device via ``blkid``."""
    result = execute_local_command(
        ["blkid", "-o", "value", "-s", "TYPE", device],
        check=False,
        capture_output=True,
    )
    return (result.stdout or b"").decode().strip()


def _fix_resolv_conf(mount_root: str, logger: Logger | None = None) -> None:
    """Ensure the guest has a working resolv.conf for the chroot build."""
    if os.path.islink(guest_resolv := os.path.join(mount_root, "etc", "resolv.conf")):
        os.remove(guest_resolv)
    if os.path.isfile(host_resolv := "/etc/resolv.conf"):
        shutil.copy2(host_resolv, guest_resolv)
    else:
        with open(guest_resolv, "w", encoding="utf-8") as resolv_file:
            resolv_file.write("nameserver 1.1.1.1\noptions timeout:2 attempts:2\n")


def detach_local(device: str, logger: Logger | None = None) -> None:
    """Detach ``device`` from NBD, ignoring errors."""
    execute_local_command(
        ["qemu-nbd", "-d", device], logger=logger, check=False, capture_output=True
    )


def mount_root(
    partitions: Partitions,
    mount_root: str,
    mount_paths: list[str],
    esp_mount_name: str = "boot/efi",
    logger: Logger | None = None,
) -> None:
    """Mount the root (and EFI, if present) partitions and bind /dev, /proc, /sys."""
    execute_local_command(["mount", partitions.root, mount_root], logger=logger)
    mount_paths.append(mount_root)
    if partitions.esp:
        esp_mount = os.path.join(mount_root, esp_mount_name)
        os.makedirs(esp_mount, exist_ok=True)
        execute_local_command(
            ["mount", partitions.esp, esp_mount], logger=logger, check=False
        )
        mount_paths.append(esp_mount)
    for source, target in (("/dev", "dev"), ("/proc", "proc"), ("/sys", "sys")):
        destination = os.path.join(mount_root, target)
        os.makedirs(destination, exist_ok=True)
        execute_local_command(["mount", "--bind", source, destination], logger=logger)
        mount_paths.append(destination)
    _fix_resolv_conf(mount_root, logger)


def parse_fdisk_partitions(fdisk_output: str, device: str) -> Partitions:
    """Parse ``fdisk -l`` output to find root and EFI partitions.

    The root partition is the largest Linux filesystem (ESP/BIOS/Microsoft/
    extended/swap/LVM/RAID types are skipped), matching the shell ``awk`` rule
    from the original image scripts.
    """
    root = ""
    root_sectors = 0
    esp = ""
    for line in fdisk_output.splitlines():
        tokens = line.split()
        if not tokens or not tokens[0].startswith(device):
            continue
        partition_type = " ".join(tokens[5:])
        if any(
            marker in partition_type
            for marker in (
                "EFI",
                "BIOS boot",
                "Microsoft",
                "extended",
                "swap",
                "LVM",
                "RAID",
            )
        ):
            if "EFI" in partition_type and not esp:
                esp = tokens[0]
            continue
        try:
            sectors = int(tokens[3])
        except (ValueError, IndexError):
            continue
        if sectors > root_sectors:
            root_sectors = sectors
            root = tokens[0]
    if not root:
        raise RuntimeError(
            f"Could not determine root partition from fdisk output:\n{fdisk_output}"
        )
    return Partitions(root=root, esp=esp or None, root_fstype=_blkid_type(root))


def prepare_attach(device: str, image: str, logger: Logger | None = None) -> None:
    """Detach any existing NBD connection, then attach ``image`` to ``device``."""
    # Clean up any already-connected NBD devices first.
    for candidate in sorted(glob.glob("/dev/nbd*")):
        execute_local_command(
            ["qemu-nbd", "-d", candidate],
            logger=logger,
            check=False,
            capture_output=True,
        )
    images.attach_nbd(device, image, logger=logger)
    time.sleep(2)


def root_partition_number(root: str, device: str) -> int:
    """Extract the partition number from a root partition of the form devpN."""
    prefix = f"{device}p"
    if not root.startswith(prefix):
        raise RuntimeError(f"Could not parse partition number from {root}")
    number = root[len(prefix) :]
    if not number.isdigit():
        raise RuntimeError(f"Could not parse partition number from {root}")
    return int(number)


def run_fdisk(device: str, logger: Logger | None = None) -> str:
    """Run ``fdisk -l`` on a device and return its output text."""
    result = execute_local_command(
        ["fdisk", "-l", device], logger=logger, capture_output=True
    )
    return (result.stdout or b"").decode()


def target_kernel_version(chroot_mount: str, logger: Logger | None = None) -> str:
    """Return the highest kernel version installed inside a chroot mount."""
    result = execute_local_command(
        [
            "chroot",
            chroot_mount,
            "bash",
            "-c",
            "ls /lib/modules | sort -V | tail -1",
        ],
        logger=logger,
        capture_output=True,
    )
    return (result.stdout or b"").decode().strip()


def unmount_all(mount_paths: list[str], logger: Logger | None = None) -> None:
    """Unmount all paths that are still mounted (best effort, lazy)."""
    for path in mount_paths:
        execute_local_command(
            ["umount", "-l", path], logger=logger, check=False, capture_output=True
        )
