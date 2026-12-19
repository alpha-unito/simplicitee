"""Shared helpers for creating and preparing disk images."""

import os
import shlex
import time

from simplicitee.utils.ssh import execute_local_command, run_root


def attach_nbd(device: str, image: str, logger=None) -> None:
    """Load the NBD module and attach the image to the device (read-only)."""
    run_root(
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


def detach_nbd(device: str, logger=None) -> None:
    """Detach an NBD device, ignoring errors if it is not currently mapped."""
    run_root(["qemu-nbd", "-d", device], logger=logger, check=False)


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
    result = run_root(
        ["blkid", "-s", "UUID", "-o", "value", device],
        logger=logger,
        check=True,
    )
    return result.stdout.decode().strip()


def get_luks_uuid(drive: str, logger=None) -> str:
    """Return the LUKS header UUID of a drive."""
    result = run_root(["cryptsetup", "luksUUID", drive], logger=logger, check=True)
    return result.stdout.decode().strip()


def is_mounted(path: str, logger=None) -> bool:
    """Check if path is currently a mount point."""
    result = run_root(
        ["mountpoint", "-q", path], logger=logger, check=False, capture_output=True
    )
    return result.returncode == 0


def luks_format(drive: str, key: str, integrity: bool = False, logger=None) -> None:
    """LUKS2-format a drive using AES-XTS (optionally integrity-protected)."""
    cmd = [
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
        cmd.extend(["--integrity", "hmac-sha256"])
    cmd.extend([drive, key])
    run_root(cmd, logger=logger)


def luks_open(drive: str, mapper: str, key: str, logger=None) -> None:
    """Open a drive through LUKS, mapping it to ``/dev/mapper/<mapper>``."""
    run_root(["cryptsetup", "open", drive, mapper, "--key-file", key], logger=logger)


def mkfs_ext4(label: str, device: str, logger=None) -> None:
    """Create an ext4 filesystem on a device."""
    run_root(["mkfs.ext4", "-L", label, device], logger=logger)


def safe_luks_close(mapper: str, logger=None) -> None:
    """Close a LUKS mapping if it is currently open, ignoring errors."""
    try:
        if (
            run_root(
                ["cryptsetup", "status", mapper],
                logger=logger,
                check=False,
                capture_output=True,
            ).returncode
            == 0
        ):
            run_root(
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
    run_root(
        [
            "bash",
            "-c",
            " && ".join(shlex.join([*cmd, src, dst]) for src, dst in mounts),
        ],
        logger=logger,
    )


def safe_nbd_detach(device: str, logger=None) -> None:
    """Detach an NBD device, ignoring errors if it is not mapped."""
    try:
        run_root(
            ["qemu-nbd", "-d", device], logger=logger, check=False, capture_output=True
        )
    except OSError as e:
        logger.warning(f"Cleanup: failed to detach NBD device {device}: {e}")


def safe_rmdir(path: str, logger=None) -> None:
    """Remove an empty directory that is not a mount point, ignoring errors."""
    try:
        if os.path.exists(path) and not is_mounted(path, logger=logger):
            os.rmdir(path)
    except OSError as e:
        logger.warning(f"Cleanup: failed to remove directory {path}: {e}")


def safe_umount(*paths: str, logger=None) -> None:
    """Unmount all paths that are currently mounted."""
    try:
        if mounted := [p for p in paths if is_mounted(p, logger=logger)]:
            run_root(
                ["umount", *mounted], logger=logger, check=False, capture_output=True
            )
    except OSError as e:
        logger.warning(f"Cleanup: failed to unmount {paths}: {e}")
