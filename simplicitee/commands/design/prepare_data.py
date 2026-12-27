import logging
import os
import subprocess
import tempfile
import tomllib

from simplicitee.utils import get_logger, paths
from simplicitee.utils.configuration_file import Config, ConfigManager, DiskEntry
from simplicitee.utils.exception import (
    ConfigurationError,
    LocalFileError,
    SimpliciTEEError,
    ValidationError,
)
from simplicitee.utils.images import (
    ImageCleanup,
    attach_nbd,
    create_qcow2,
    generate_luks_key,
    get_filesystem_uuid,
    get_luks_uuid,
    mkfs_ext4,
    prepare_luks_filesystem,
    safe_luks_close,
    safe_mount,
    safe_umount,
)
from simplicitee.utils.kbs import provision_kbs_resource
from simplicitee.utils.paths import require_tools
from simplicitee.utils.ssh import execute_local_command

log = get_logger("simplicitee", level=logging.INFO)


def prepare_data(step_name: str, data_file: str) -> None:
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

    Raises:
        LocalFileError: if the data file does not exist.
        ValidationError: if the disk specifications are invalid.
        ConfigurationError: if the TOML is malformed or the config is unusable.
    """

    step_folder_path = paths.get_step_folder(step_name)

    if not os.path.exists(data_file):
        raise LocalFileError(f"Data file does not exist: {data_file}")

    # External tools required by this command (image + LUKS + mount helpers).
    require_tools(
        "qemu-img",
        "qemu-nbd",
        "modprobe",
        "cryptsetup",
        "mkfs.ext4",
        "blkid",
        "mount",
        "umount",
        "mountpoint",
        "head",
        "du",
        "cp",
        "chown",
        "ls",
    )

    # Load the TOML file with disk specifications
    log.info(f"Loading disk specifications from: {data_file}")
    try:
        with open(data_file, mode="rb") as f:
            data_config = tomllib.load(f)

        if "disks" not in data_config:
            raise ConfigurationError("TOML file must contain a 'disks' array")

        disks_spec = data_config["disks"]
        if not disks_spec:
            raise ValidationError("No disks specified in the configuration file")

        log.info(f"Found {len(disks_spec)} disk(s) in the specifications file")
    except (OSError, KeyError, tomllib.TOMLDecodeError) as e:
        raise ConfigurationError(f"Failed to load disk specifications: {e}") from e

    # Validate disk specifications
    for idx, disk in enumerate(disks_spec):
        if "name" not in disk:
            raise ValidationError(f"Disk #{idx} missing 'name' field")
        if "remote_mount" not in disk:
            raise ValidationError(
                f"Disk '{disk.get('name')}' missing 'remote_mount' field"
            )
        if "files" not in disk:
            raise ValidationError(f"Disk '{disk.get('name')}' missing 'files' field")
        if "type" not in disk:
            raise ValidationError(f"Disk '{disk.get('name')}' missing 'type' field")
        if disk["type"] not in ["plain", "enc", "integ"]:
            raise ValidationError(
                f"Disk '{disk.get('name')}' has invalid type: {disk['type']}"
            )
        if "username" not in disk:
            raise ValidationError(f"Disk '{disk.get('name')}' missing 'username' field")

        # Verify all files exist
        for file_path in disk["files"]:
            if not os.path.exists(file_path):
                raise LocalFileError(f"File or folder does not exist: {file_path}")

    # Load existing configuration
    config_file_path = paths.get_step_config_file(step_name)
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
        cfg = Config.model_validate(data)
        mgr.model = cfg
        mgr.save()

    if (disk_entries := cfg.disks) is None:
        raise ConfigurationError("Configuration 'disks' field is not initialized.")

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
            raise ValidationError(
                f"Duplicate disk name '{disk_name}' in specifications"
            )
        if disk_name in existing_disk_names:
            raise ValidationError(
                f"Disk name '{disk_name}' already exists in configuration"
            )
        if mount_point in specified_mount_points:
            raise ValidationError(
                f"Duplicate mount point '{mount_point}' in specifications"
            )
        if mount_point in existing_mount_points:
            raise ValidationError(
                f"Mount point '{mount_point}' already exists in configuration"
            )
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
                size = int(
                    execute_local_command(["du", "-sb", file_path], logger=log)
                    .stdout.decode()
                    .split()[0]
                )
                total_size += size
                log.info(f"  {file_path}: {size} bytes")
            except (ValueError, OSError, subprocess.CalledProcessError) as e:
                raise SimpliciTEEError(
                    f"Failed to calculate size for {file_path}: {e}"
                ) from e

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
        mount_point = os.path.join(base_mnt, f"{disk_name}_enc")
        is_encrypted = disk_type != "plain"
        mapper_name = f"luks_{disk_name}"

        log.info(f"Creating disk image: {disk_img}")
        with ImageCleanup(
            umount_paths=[mount_point],
            mappers=[mapper_name] if is_encrypted else [],
            nbd_devices=[nbd_device],
            rmdir_paths=[mount_point],
            logger=log,
        ):
            # Step 1: Create qcow2 image
            log.info("[1/6] Creating qcow2 image")
            create_qcow2(disk_img, str(required_size), logger=log)

            # Step 2: Attach NBD device
            log.info("[2/6] Attaching NBD device")
            attach_nbd(nbd_device, disk_img, logger=log)

            luks_uuid = None
            fs_uuid = None

            if is_encrypted:
                # Encrypted disk (confidential or integrity)
                # Step 3: Generate LUKS key (256 bits = 32 bytes)
                log.info("[3/6] Generating LUKS key")
                generate_luks_key(disk_key, logger=log)
                log.info(f"LUKS key generated: {disk_key}")

                # Step 4: LUKS format + open + filesystem
                use_integrity = disk_type == "integ"
                log.info(f"[4/6] Formatting with LUKS2 (integrity={use_integrity})")
                if use_integrity:
                    log.info("Integrity protection enabled (hmac-sha256)")
                prepare_luks_filesystem(
                    nbd_device,
                    mapper_name,
                    disk_key,
                    f"{disk_name}fs",
                    integrity=use_integrity,
                    logger=log,
                )

                # Mount
                log.info("Mounting encrypted filesystem")
                os.makedirs(mount_point, exist_ok=True)
                safe_mount((f"/dev/mapper/{mapper_name}", mount_point), logger=log)

                # Get LUKS UUID
                luks_uuid = get_luks_uuid(nbd_device, logger=log)
                log.info(f"LUKS UUID: {luks_uuid}")

            else:
                # No encryption - just create filesystem directly
                log.info("[3/6] Creating ext4 filesystem (no encryption)")
                mkfs_ext4(f"{disk_name}fs", nbd_device, logger=log)

                # Get filesystem UUID
                log.info("Reading filesystem UUID")
                fs_uuid = get_filesystem_uuid(nbd_device, logger=log)
                log.info(f"Filesystem UUID: {fs_uuid}")

                log.info("[4/6] Mounting filesystem")
                os.makedirs(mount_point, exist_ok=True)
                safe_mount((nbd_device, mount_point), logger=log)

            # Step 5: Copy files
            log.info("[5/6] Copying files")
            for file_path in files_to_copy:
                basename = os.path.basename(file_path)
                dest_path = os.path.join(mount_point, basename)

                log.info(f"Copying: {file_path} -> {dest_path}")
                if os.path.isdir(file_path):
                    execute_local_command(
                        ["cp", "-r", file_path, dest_path], logger=log
                    )
                else:
                    execute_local_command(["cp", file_path, dest_path], logger=log)

                log.info(f"Setting ownership to {username}:{username}")
                try:
                    execute_local_command(
                        ["chown", "-R", f"{username}:{username}", dest_path],
                        logger=log,
                        check=False,
                    )
                except OSError as e:
                    log.warning(f"Failed to chown {dest_path} to {username}: {e}")

            # Verify contents
            log.info("[6/6] Verifying disk contents...")
            execute_local_command(["ls", "-lah", mount_point], logger=log)

            # Unmount before cleanup
            log.info("Unmounting filesystem...")
            safe_umount(mount_point, logger=log)

            if disk_type != "plain":
                # Close LUKS
                log.info("Closing LUKS device...")
                safe_luks_close(mapper_name, logger=log)

        # Provision key to KBS for encrypted disks
        if disk_type != "plain":
            kbs_resource = f"{step_name}/keys/{disk_name}.key"
            log.info(f"Provisioning key to KBS: {kbs_resource}")
            provision_kbs_resource(
                kbs_client,
                kbs_cert,
                auth_private_key,
                kbs_resource,
                disk_key,
                logger=log,
            )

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
        disk_entries.append(disk_entry)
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
