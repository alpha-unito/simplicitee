import logging
import os
import subprocess
import tempfile
import tomllib

from simplicitee import *
from simplicitee.utils import get_logger
from simplicitee.utils.configuration_file import *
from simplicitee.utils.ssh import execute_local_command

log = get_logger("simplicitee", level=logging.INFO)


def run_root(cmd, logger=None, **kwargs):
    """
    Run a command with root privileges (via sudo) if we're not already root.
    """
    if os.geteuid() != 0 and cmd and cmd[0] != "sudo":
        cmd = ["sudo"] + cmd
    return execute_local_command(cmd, logger=logger, **kwargs)


class DataEncryptionCleanup:
    """Context manager for cleanup operations during data encryption."""

    def __init__(self, nbd_device, mount_point, mapper_name, logger):
        self.nbd_device = nbd_device
        self.mount_point = mount_point
        self.mapper_name = mapper_name
        self.logger = logger

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.logger.info("Cleanup: unmounting and detaching devices...")

        # Unmount if mounted
        try:
            result = run_root(
                ["mountpoint", "-q", self.mount_point], check=False, capture_output=True
            )
            if result.returncode == 0:  # Is mounted
                run_root(
                    ["umount", "-R", self.mount_point],
                    logger=self.logger,
                    check=False,
                    capture_output=True,
                )
        except OSError as e:
            self.logger.warning(f"Cleanup: failed to unmount {self.mount_point}: {e}")

        # Close LUKS if needed
        if self.mapper_name:
            try:
                result = run_root(
                    ["cryptsetup", "status", self.mapper_name],
                    check=False,
                    capture_output=True,
                )
                if result.returncode == 0:
                    run_root(
                        ["cryptsetup", "luksClose", self.mapper_name],
                        logger=self.logger,
                        check=False,
                        capture_output=True,
                    )
            except OSError as e:
                self.logger.warning(
                    f"Cleanup: failed to close LUKS {self.mapper_name}: {e}"
                )

        # Detach NBD
        try:
            run_root(
                ["qemu-nbd", "-d", self.nbd_device],
                logger=self.logger,
                check=False,
                capture_output=True,
            )
        except OSError as e:
            self.logger.warning(
                f"Cleanup: failed to detach NBD device {self.nbd_device}: {e}"
            )

        # Remove mount point
        try:
            if os.path.exists(self.mount_point):
                result = run_root(
                    ["mountpoint", "-q", self.mount_point],
                    check=False,
                    capture_output=True,
                )
                if result.returncode != 0:  # Not a mountpoint
                    os.rmdir(self.mount_point)
        except OSError as e:
            self.logger.warning(
                f"Cleanup: failed to remove mount point {self.mount_point}: {e}"
            )


def prepare_data(step_name, data_file):
    """
    Create multiple disk images with different encryption types based on specifications.

    This function:
    1. Reads a TOML file containing disk specifications with encryption types
    2. Creates a qcow2 image for each disk (with or without LUKS encryption)
    3. Copies the specified files/folders into each disk image
    4. Provisions keys to KBS for encrypted disks
    5. Updates configuration file with disk information

    Args:
        step_name (str): Name of the step/configuration
        data_file (str): Path to TOML file containing disk specifications

    TOML format:
        [[disks]]
        name = "d1"
        remote_mount = "/mnt/disk1"
        files = ["/path/to/file1", "/path/to/dir"]
        type = "integ"  # or "plain" or "enc"
        # Optional per-disk overhead. Can be a fractional value (e.g. 0.2 for 20%)
        # or a percentage string (e.g. "20%"). If omitted, default 0.2 (20%) is used.
        overhead = 0.15

    Returns:
        int: 0 on success, 1 on failure
    """

    # Check if the step folder and configuration file exist
    step_folder_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name)
    if not os.path.exists(step_folder_path):
        log.error(f"Step folder does not exist: {step_folder_path}")
        return

    if not os.path.exists(data_file):
        log.error(f"Data file does not exist: {data_file}")
        return 1

    # Load the TOML file with disk specifications
    log.info(f"Loading disk specifications from: {data_file}")
    try:
        with open(data_file, mode="rb") as f:
            data_config = tomllib.load(f)

        if "disks" not in data_config:
            log.error("TOML file must contain a 'disks' array")
            return 1

        disks_spec = data_config["disks"]
        if not disks_spec:
            log.error("No disks specified in the configuration file")
            return 1

        log.info(f"Found {len(disks_spec)} disk(s) in the specifications file")
    except (OSError, KeyError, tomllib.TOMLDecodeError) as e:
        log.error(f"Failed to load disk specifications: {e}")
        return 1

    # Validate disk specifications
    for idx, disk in enumerate(disks_spec):
        if "name" not in disk:
            log.error(f"Disk #{idx} missing 'name' field")
            return 1
        if "remote_mount" not in disk:
            log.error(f"Disk '{disk.get('name')}' missing 'remote_mount' field")
            return 1
        if "files" not in disk:
            log.error(f"Disk '{disk.get('name')}' missing 'files' field")
            return 1
        if "type" not in disk:
            log.error(f"Disk '{disk.get('name')}' missing 'type' field")
            return 1
        if disk["type"] not in ["plain", "enc", "integ"]:
            log.error(f"Disk '{disk.get('name')}' has invalid type: {disk['type']}")
            return 1
        if "username" not in disk:
            log.error(f"Disk '{disk.get('name')}' missing 'username' field")
            return 1

        # Verify all files exist
        for file_path in disk["files"]:
            if not os.path.exists(file_path):
                log.error(f"File or folder does not exist: {file_path}")
                return 1

    # Load existing configuration
    config_file_path = os.path.join(step_folder_path, SIMPLICITEE_STEP_CONF_FILENAME)
    mgr = ConfigManager(config_file_path)
    cfg = mgr.load()

    # Attestation variables
    kbs_client = cfg.attestation.kbs_client
    auth_private_key = cfg.attestation.kbs_admin_key
    kbs_cert = cfg.attestation.kbs_cert_file

    # Ensure disks field exists
    if cfg.disks is None:
        # Initialize disks in the config
        data = cfg.to_dict()
        data["disks"] = []
        cfg = Config.parse_obj(data)
        mgr.model = cfg
        mgr.save()

    # if in the disks_spec there are disks with the same name, or that already exist in cfg, error out
    # the same applies for mount points
    existing_disk_names = {disk.name for disk in (cfg.disks or [])}
    existing_mount_points = {disk.mount_point for disk in (cfg.disks or [])}
    specified_disk_names = set()
    specified_mount_points = set()
    for disk in disks_spec:
        disk_name = disk["name"]
        mount_point = disk["remote_mount"]
        if disk_name in specified_disk_names:
            log.error(f"Duplicate disk name '{disk_name}' in specifications")
            return 1
        if disk_name in existing_disk_names:
            log.error(f"Disk name '{disk_name}' already exists in configuration")
            return 1
        if mount_point in specified_mount_points:
            log.error(f"Duplicate mount point '{mount_point}' in specifications")
            return 1
        if mount_point in existing_mount_points:
            log.error(f"Mount point '{mount_point}' already exists in configuration")
            return 1
        specified_mount_points.add(mount_point)
        specified_disk_names.add(disk_name)

    # Base directory for mountpoints (user-writable, instead of /mnt/...)
    base_mnt = os.path.join(tempfile.gettempdir(), "simplicitee_data")
    os.makedirs(base_mnt, exist_ok=True)

    # Process each disk
    nbd_base = 2
    for disk_idx, disk_spec in enumerate(disks_spec):
        disk_name = disk_spec["name"]
        remote_mount = disk_spec["remote_mount"]
        files_to_copy = disk_spec["files"]
        disk_type = disk_spec["type"]
        username = disk_spec["username"]

        log.info("")
        log.info("=" * 60)
        log.info(f"Processing disk {disk_idx + 1}/{len(disks_spec)}: {disk_name}")
        log.info(f"  Type: {disk_type}")
        log.info(f"  Mount point: {remote_mount}")
        log.info(f"  Files: {len(files_to_copy)}")
        log.info(f"  Username (owner): {username}")
        log.info("=" * 60)

        # Calculate required size
        log.info("Calculating required disk space...")
        total_size = 0
        for file_path in files_to_copy:
            try:
                result = execute_local_command(["du", "-sb", file_path], logger=log)
                size = int(result.stdout.decode().split()[0])
                total_size += size
                log.info(f"  {file_path}: {size} bytes")
            except (ValueError, OSError, subprocess.CalledProcessError) as e:
                log.error(f"Failed to calculate size for {file_path}: {e}")
                return 1

        # Determine overhead to apply: per-disk TOML `overhead` if present, otherwise default to 20%.
        # Two-component overhead calculation
        # Component A (calculated): a base percent of the data+fs-overhead
        #   base_percent = 5% (0.05). If integrity is requested, add another 5%.
        #   component_a = (total_size + fs_overhead) * base_percent
        # Component B (TOML): a fraction specified in TOML (e.g. 0.2 or "20%")
        #   component_b = component_a * toml_fraction

        fs_overhead = 100 * 1024 * 1024
        total_base = total_size + fs_overhead
        base_percent = 0.05
        if disk_type == "integ":
            base_percent += 0.05
        component_a = total_base * base_percent

        # Parse TOML-provided secondary fraction (applies to component_a).
        default_toml_frac = 0.20
        toml_frac = default_toml_frac
        if "overhead" in disk_spec:
            raw = disk_spec["overhead"]
            try:
                if isinstance(raw, str) and raw.strip().endswith("%"):
                    toml_frac = float(raw.strip().rstrip("%")) / 100.0
                else:
                    toml_frac = float(raw)
            except (ValueError, TypeError):
                log.warning(
                    f"Invalid overhead value for disk '{disk_name}': {raw}. Using default {default_toml_frac}"
                )
                toml_frac = default_toml_frac
        if toml_frac < 0:
            log.warning(
                f"Negative TOML overhead for disk '{disk_name}' not allowed. Using default of {default_toml_frac}."
            )
            toml_frac = default_toml_frac
        component_b = component_a * toml_frac

        required_size = int(total_base + component_a + component_b)
        log.info(f"Total data size (files): {total_size/1024/1024:.2f} MiB")
        log.info(f"Fixed filesystem overhead: {fs_overhead/1024/1024:.2f} MiB")
        log.info(
            f"Base percent applied: {base_percent * 100}% -> {int(component_a)/1024/1024:.2f} MiB"
        )
        log.info(
            f"Further overhead added: {toml_frac * 100}% -> {int(component_b)/1024/1024:.2f} MiB"
        )

        # Align required size to 1 MiB boundary to avoid device/sector alignment
        # errors when formatting/using the block device (cryptsetup/qemu-nbd).
        alignment = 1024 * 1024
        if required_size % alignment != 0:
            aligned_size = ((required_size + alignment - 1) // alignment) * alignment
            log.info(
                f"Rounding required size up from {required_size} to {aligned_size} bytes for 1 MiB alignment"
            )
            required_size = aligned_size
        log.info(
            f"Required image size (final, aligned): {required_size/1024/1024:.2f} MiB"
        )

        # Define disk-specific paths
        disk_img = os.path.join(step_folder_path, f"{disk_name}.qcow2")
        disk_key = os.path.join(step_folder_path, f"{disk_name}.key")
        nbd_device = f"/dev/nbd{nbd_base + disk_idx}"
        # mount_point = f"/mnt/{disk_name}_enc"
        mount_point = os.path.join(base_mnt, f"{disk_name}_enc")
        mapper_name = f"luks_{disk_name}" if disk_type != "plain" else None

        log.info(f"Creating disk image: {disk_img}")
        with DataEncryptionCleanup(nbd_device, mount_point, mapper_name, log):
            # Step 1: Create qcow2 image
            log.info("[1/6] Creating qcow2 image")
            execute_local_command(
                ["qemu-img", "create", "-f", "qcow2", disk_img, str(required_size)],
                logger=log,
            )

            # Step 2: Attach NBD device
            log.info("[2/6] Attaching NBD device")
            run_root(["modprobe", "nbd", "max_part=32"], logger=log, check=False)
            run_root(["qemu-nbd", "-d", nbd_device], logger=log, check=False)
            run_root(["qemu-nbd", "-c", nbd_device, disk_img], logger=log)
            execute_local_command(["sleep", "2"], logger=log)

            luks_uuid = None
            fs_uuid = None

            if disk_type == "plain":
                # No encryption - just create filesystem directly
                log.info("[3/6] Creating ext4 filesystem (no encryption)")
                run_root(["mkfs.ext4", "-L", f"{disk_name}fs", nbd_device], logger=log)

                # Get filesystem UUID
                log.info("Reading filesystem UUID")
                result = run_root(
                    ["blkid", "-s", "UUID", "-o", "value", nbd_device],
                    logger=log,
                    capture_output=True,
                )
                fs_uuid = result.stdout.decode().strip()
                log.info(f"Filesystem UUID: {fs_uuid}")

                log.info("[4/6] Mounting filesystem")
                os.makedirs(mount_point, exist_ok=True)
                run_root(["mount", nbd_device, mount_point], logger=log)

            else:
                # Encrypted disk (confidential or integrity)
                # Step 3: Generate LUKS key (256 bits = 32 bytes)
                log.info("[3/6] Generating LUKS key")
                with open(disk_key, "wb") as f:
                    result = execute_local_command(
                        ["head", "-c", "32", "/dev/urandom"],
                        logger=log,
                        capture_output=True,
                    )
                    f.write(result.stdout)
                os.chmod(disk_key, 0o600)
                log.info(f"LUKS key generated: {disk_key}")

                # Step 4: LUKS format
                use_integrity = disk_type == "integ"
                log.info(f"[4/6] Formatting with LUKS2 (integrity={use_integrity})")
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

                if use_integrity:
                    luks_cmd.extend(["--integrity", "hmac-sha256"])
                    log.info("Integrity protection enabled (hmac-sha256)")

                luks_cmd.extend([nbd_device, disk_key])
                run_root(luks_cmd, logger=log)

                # Open LUKS device
                log.info("Opening LUKS device")
                run_root(
                    [
                        "cryptsetup",
                        "open",
                        nbd_device,
                        mapper_name,
                        "--key-file",
                        disk_key,
                    ],
                    logger=log,
                )

                # Create filesystem
                log.info("Creating ext4 filesystem")
                run_root(
                    ["mkfs.ext4", "-L", f"{disk_name}fs", f"/dev/mapper/{mapper_name}"],
                    logger=log,
                )

                # Mount
                log.info("Mounting encrypted filesystem")
                os.makedirs(mount_point, exist_ok=True)
                run_root(
                    ["mount", f"/dev/mapper/{mapper_name}", mount_point], logger=log
                )

                # Get LUKS UUID
                result = run_root(["cryptsetup", "luksUUID", nbd_device], logger=log)
                luks_uuid = result.stdout.decode().strip()
                log.info(f"LUKS UUID: {luks_uuid}")

            # Step 5: Copy files
            log.info("[5/6] Copying files")
            for file_path in files_to_copy:
                basename = os.path.basename(file_path)
                dest_path = os.path.join(mount_point, basename)

                log.info(f"Copying: {file_path} -> {dest_path}")
                if os.path.isdir(file_path):
                    run_root(["cp", "-r", file_path, dest_path], logger=log)
                else:
                    run_root(["cp", file_path, dest_path], logger=log)

                log.info(f"Setting ownership to {username}:{username}")
                try:
                    run_root(
                        ["chown", "-R", f"{username}:{username}", dest_path],
                        logger=log,
                        check=False,
                    )
                except OSError as e:
                    log.warning(f"Failed to chown {dest_path} to {username}: {e}")

            # Verify contents
            log.info("[6/6] Verifying disk contents...")
            result = execute_local_command(["ls", "-lah", mount_point], logger=log)

            # Unmount before cleanup
            log.info("Unmounting filesystem...")
            run_root(["umount", mount_point], logger=log, check=False)

            if disk_type != "plain":
                # Close LUKS
                log.info("Closing LUKS device...")
                run_root(
                    ["cryptsetup", "luksClose", mapper_name], logger=log, check=False
                )

        # Provision key to KBS for encrypted disks
        if disk_type != "plain":
            kbs_resource = f"{step_name}/keys/{disk_name}.key"
            log.info(f"Provisioning key to KBS: {kbs_resource}")
            kbs_cmd = [
                kbs_client,
                "--cert-file",
                kbs_cert,
                "--url",
                "https://127.0.0.1:4433",
                "config",
                "--auth-private-key",
                auth_private_key,
                "set-resource",
                "--path",
                kbs_resource,
                "--resource-file",
                disk_key,
            ]
            execute_local_command(kbs_cmd, logger=log)

        # Add disk to configuration
        log.info("Adding disk to configuration file...")
        stored_uuid = luks_uuid if luks_uuid else fs_uuid
        # Create new disk entry and append to cfg.disks
        disk_entry = DiskEntry(
            name=disk_name,
            mount_point=remote_mount,
            type=disk_type,
            key=(
                f"kbs:///{step_name}/keys/{disk_name}.key"
                if disk_type != "plain"
                else ""
            ),
            UUID=stored_uuid if stored_uuid else "",
        )
        cfg.disks.append(disk_entry)

        mgr.model = cfg
        mgr.save()

        log.info("")
        log.info("=" * 60)
        log.info(f"Disk '{disk_name}' created successfully!")
        log.info(f"  Image: {disk_img}")
        if disk_type != "plain":
            log.info(f"  Key: {disk_key}")
            log.info(f"  LUKS UUID: {luks_uuid}")
            log.info(f"  KBS resource: {kbs_resource}")
        else:
            log.info(f"  Filesystem UUID: {fs_uuid}")
        log.info(f"  Type: {disk_type}")
        log.info(f"  Files: {len(files_to_copy)}")
        log.info("=" * 60)

    log.info("")
    log.info("=" * 60)
    log.info("All disks created successfully!")
    log.info(f"Total disks: {len(disks_spec)}")
    log.info("=" * 60)

    return 0
