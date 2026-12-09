import json
import logging
import os
import tempfile

from simplicitee import *
from simplicitee.utils import get_logger
from simplicitee.utils.configuration_file import *
from simplicitee.utils.ssh import execute_local_command

log = get_logger("simplicitee", level=logging.INFO)


def run_root(cmd, logger=None, **kwargs):
    # If we’re not root, prepend sudo
    if os.geteuid() != 0 and (not cmd or cmd[0] != "sudo"):
        cmd = ["sudo"] + cmd
    return execute_local_command(cmd, logger=logger, **kwargs)


def chmod_root(path: str, mode: int, logger=None):
    """
    Change permissions on `path` using root privileges.
    """
    perm_str = oct(mode)[2:]  # 0o644 -> "644"
    run_root(["chmod", perm_str, path], logger=logger)


def write_root_file(
    target_path: str, content: str, logger=None, mode: int | None = None
):
    """
    Write `content` to `target_path` on a (possibly root-owned) filesystem.

    Steps:
    - create a temp file as the normal user
    - write content into it
    - sudo mkdir -p the parent dir
    - sudo mv the temp file into place
    - optionally sudo chmod the target file to `mode`
    """
    # 1. temp file as normal user
    fd, tmp_path = tempfile.mkstemp()
    try:
        with os.fdopen(fd, "w") as f:
            f.write(content)

        # 2. ensure parent dir exists (as root)
        parent = os.path.dirname(target_path)
        if parent:
            run_root(["mkdir", "-p", parent], logger=logger)

        # 3. move file into place as root
        run_root(["mv", tmp_path, target_path], logger=logger)

        # 4. chmod as root if requested
        if mode is not None:
            # convert 0o644 -> "644"
            perm_str = oct(mode)[2:]
            run_root(["chmod", perm_str, target_path], logger=logger)

    finally:
        # If mv failed, make sure temp file is gone
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


class EncryptionCleanup:
    """Context manager for cleanup operations during disk encryption."""

    def __init__(self, nbd_src, nbd_dst, src_mnt, dst_mnt, logger):
        self.nbd_src = nbd_src
        self.nbd_dst = nbd_dst
        self.src_mnt = src_mnt
        self.dst_mnt = dst_mnt
        self.logger = logger

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.logger.info("Cleanup: unmounting filesystems and detaching NBD devices...")

        # Unmount source
        self._safe_umount(f"{self.src_mnt}/boot/efi")
        self._safe_umount(f"{self.src_mnt}/boot")
        self._safe_umount(self.src_mnt)

        # Unmount destination
        self._safe_umount(f"{self.dst_mnt}/boot/efi")
        self._safe_umount(f"{self.dst_mnt}/dev")
        self._safe_umount(f"{self.dst_mnt}/proc")
        self._safe_umount(f"{self.dst_mnt}/sys")
        self._safe_umount(f"{self.dst_mnt}/run/systemd/resolve")
        self._safe_umount(self.dst_mnt)

        # Close LUKS
        try:
            run_root(
                ["cryptsetup", "status", "luksroot"],
                logger=self.logger,
                check=False,
                capture_output=True,
            )
            run_root(
                ["cryptsetup", "luksClose", "luksroot"],
                logger=self.logger,
                check=False,
                capture_output=True,
            )
        except OSError as e:
            self.logger.warning(f"Cleanup: failed to close LUKS 'luksroot': {e}")

        # Detach NBD
        self._safe_nbd_detach(self.nbd_src)
        self._safe_nbd_detach(self.nbd_dst)

        # Remove mount directories
        for mnt_dir in [self.src_mnt, self.dst_mnt]:
            try:
                if os.path.exists(mnt_dir):
                    result = run_root(
                        ["mountpoint", "-q", mnt_dir], check=False, capture_output=True
                    )
                    if result.returncode != 0:  # Not a mountpoint
                        os.rmdir(mnt_dir)
            except OSError as e:
                self.logger.warning(
                    f"Cleanup: failed to remove mount directory {mnt_dir}: {e}"
                )

    def _safe_umount(self, path):
        """Safely unmount a path if it's mounted."""
        try:
            result = run_root(
                ["mountpoint", "-q", path], check=False, capture_output=True
            )
            if result.returncode == 0:  # Is mounted
                run_root(
                    ["umount", "-R", path],
                    logger=self.logger,
                    check=False,
                    capture_output=True,
                )
        except OSError as e:
            self.logger.warning(f"Cleanup: failed to unmount {path}: {e}")

    def _safe_nbd_detach(self, nbd_device):
        """Safely detach an NBD device."""
        try:
            run_root(
                ["qemu-nbd", "-d", nbd_device],
                logger=self.logger,
                check=False,
                capture_output=True,
            )
        except OSError as e:
            self.logger.warning(
                f"Cleanup: failed to detach NBD device {nbd_device}: {e}"
            )


def encrypt_image(step_name, integrity=False):
    """
    Encrypt a VM image using LUKS full-disk encryption.

    This function implements the same logic as try_fde.sh:
    1. Attach source image read-only and identify partitions
    2. Create destination encrypted qcow2 with ESP + LUKS root
    3. Generate LUKS key and provision to KBS
    4. Format and open LUKS partition
    5. Copy source to destination using rsync
    6. Configure crypttab/fstab and initramfs hooks
    7. Generate new initramfs with AA/CDH for key retrieval
    8. Extract kernel and initramfs artifacts

    Args:
        step_name (str): Name of the step/configuration to encrypt
    """
    log.info("Getting the hardware type from the configuration")
    config_file_path = os.path.join(
        SIMPLICITEE_STEPS_FOLDER, step_name, SIMPLICITEE_STEP_CONF_FILENAME
    )
    if not os.path.exists(config_file_path):
        log.error(f"Configuration file does not exist: {config_file_path}")
        return

    mgr = ConfigManager(config_file_path)
    cfg = mgr.load()
    hardware_type = cfg.remote_config.hardware_type
    log.info(f"Detected hardware type: {hardware_type}")

    # Variable bindings from bash script
    SRC_IMG = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name, SIMPLICITEE_IMAGE_NAME)
    if integrity:
        DEST_IMG = os.path.join(
            SIMPLICITEE_STEPS_FOLDER, step_name, SIMPLICITEE_INTEG_IMAGE_NAME
        )
        lk = SIMPLICITEE_ROOT_LUKS_INTEG_KEY
        LUKS_KEY = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name, lk)
    else:
        DEST_IMG = os.path.join(
            SIMPLICITEE_STEPS_FOLDER, step_name, SIMPLICITEE_ENC_IMAGE_NAME
        )
        lk = SIMPLICITEE_ROOT_LUKS_KEY
        LUKS_KEY = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name, lk)

    NBD_SRC = "/dev/nbd0"
    NBD_DST = "/dev/nbd1"
    KBS_RESOURCE = f"{step_name}/keys/{lk}"
    BASE_MNT = os.path.join(tempfile.gettempdir(), "simplicitee")
    SRC_MNT = os.path.join(BASE_MNT, "src")
    DST_MNT = os.path.join(BASE_MNT, "dst")

    # Attestation variables
    kbs_client = cfg.attestation.kbs_client
    auth_private_key = cfg.attestation.kbs_admin_key
    kbs_cert = cfg.attestation.kbs_cert_file

    # Verify source image exists
    if not os.path.exists(SRC_IMG):
        log.error(f"Source image not found: {SRC_IMG}")
        return 1

    log.info(f"Starting encryption of {SRC_IMG}")

    # Get virtual size of source image
    result = execute_local_command(
        ["qemu-img", "info", "--output=json", SRC_IMG], logger=log
    )
    img_info = json.loads(result.stdout.decode())
    VBYTES = img_info["virtual-size"]
    log.info(f"Source image virtual size: {VBYTES} bytes")

    # Setup cleanup context
    with EncryptionCleanup(NBD_SRC, NBD_DST, SRC_MNT, DST_MNT, log):
        # ========== Step 1: Attach source image ==========
        log.info("[1/8] Attach source image (read-only) and mount it")
        run_root(["modprobe", "nbd", "max_part=32"], logger=log)
        run_root(["qemu-nbd", "-d", NBD_SRC], logger=log, check=False)
        run_root(["qemu-nbd", "-c", NBD_SRC, SRC_IMG], logger=log)
        execute_local_command(["sleep", "2"], logger=log)

        # Identify partitions
        result = run_root(["fdisk", "-l", NBD_SRC], logger=log)
        fdisk_output = result.stdout.decode()

        # Find root partition (largest non-special partition)
        SRC_ROOT = None
        max_size = 0
        for line in fdisk_output.split("\n"):
            if NBD_SRC in line and not any(
                x in line
                for x in [
                    "EFI",
                    "BIOS boot",
                    "Microsoft",
                    "extended",
                    "swap",
                    "LVM",
                    "RAID",
                ]
            ):
                parts = line.split()
                if len(parts) >= 5:
                    try:
                        size = int(parts[3])
                        if size > max_size:
                            max_size = size
                            SRC_ROOT = parts[0]
                    except (ValueError, IndexError):
                        continue

        # Find ESP partition
        SRC_ESP = None
        for line in fdisk_output.split("\n"):
            if "EFI System" in line:
                SRC_ESP = line.split()[0]
                break

        if not SRC_ROOT:
            raise RuntimeError("Could not find source root partition")

        log.info(f"Source root partition: {SRC_ROOT}")
        if SRC_ESP:
            log.info(f"Source ESP partition: {SRC_ESP}")

        # Mount source
        os.makedirs(SRC_MNT, exist_ok=True)
        run_root(["mount", "-o", "ro", SRC_ROOT, SRC_MNT], logger=log)

        if SRC_ESP:
            os.makedirs(f"{SRC_MNT}/boot/efi", exist_ok=True)
            run_root(
                ["mount", "-o", "ro", SRC_ESP, f"{SRC_MNT}/boot/efi"],
                logger=log,
                check=False,
            )

        # Check for separate /boot partition
        fstab_path = f"{SRC_MNT}/etc/fstab"
        if os.path.exists(fstab_path):
            with open(fstab_path) as f:
                for line in f:
                    if line.strip() and not line.startswith("#"):
                        parts = line.split()
                        if len(parts) >= 2 and parts[1] == "/boot":
                            boot_spec = parts[0]
                            SRC_BOOT = None

                            if boot_spec.startswith("UUID="):
                                uuid = boot_spec[5:]
                                result = execute_local_command(
                                    [
                                        "blkid",
                                        "-l",
                                        "-t",
                                        f"UUID={uuid}",
                                        "-o",
                                        "device",
                                    ],
                                    logger=log,
                                    check=False,
                                )
                                if result.returncode == 0:
                                    SRC_BOOT = result.stdout.decode().strip()
                            elif boot_spec.startswith("LABEL="):
                                label = boot_spec[6:]
                                result = execute_local_command(
                                    [
                                        "blkid",
                                        "-l",
                                        "-t",
                                        f"LABEL={label}",
                                        "-o",
                                        "device",
                                    ],
                                    logger=log,
                                    check=False,
                                )
                                if result.returncode == 0:
                                    SRC_BOOT = result.stdout.decode().strip()
                            elif boot_spec.startswith("/dev/"):
                                SRC_BOOT = boot_spec

                            if SRC_BOOT and os.path.exists(SRC_BOOT):
                                os.makedirs(f"{SRC_MNT}/boot", exist_ok=True)
                                run_root(
                                    ["mount", "-o", "ro", SRC_BOOT, f"{SRC_MNT}/boot"],
                                    logger=log,
                                    check=False,
                                )
                            break

        # Verify AA and CDH exist
        aa_path = f"{SRC_MNT}/usr/local/bin/attestation-agent"
        cdh_path = f"{SRC_MNT}/usr/local/bin/confidential-data-hub"
        if not (os.path.exists(aa_path) and os.path.exists(cdh_path)):
            raise RuntimeError(
                "Attestation Agent or Confidential Data Hub not found in source image"
            )

        # Detect kernel version
        modules_dir = f"{SRC_MNT}/lib/modules"
        if os.path.exists(modules_dir):
            kernel_versions = sorted(os.listdir(modules_dir))
            if kernel_versions:
                KVER_SRC = kernel_versions[-1]
                log.info(f"Detected kernel version: {KVER_SRC}")
            else:
                raise RuntimeError("Could not detect kernel version in source image")
        else:
            raise RuntimeError("No kernel modules found in source image")

        # ========== Step 2: Create destination encrypted image ==========
        log.info("[2/8] Create destination encrypted qcow2 (ESP + LUKS root)")
        if integrity:
            execute_local_command(
                ["qemu-img", "create", "-f", "qcow2", DEST_IMG, "30G"], logger=log
            )
        else:
            execute_local_command(
                ["qemu-img", "create", "-f", "qcow2", DEST_IMG, str(VBYTES)], logger=log
            )

        run_root(["qemu-nbd", "-d", NBD_DST], logger=log, check=False)
        run_root(["qemu-nbd", "-c", NBD_DST, DEST_IMG], logger=log)
        execute_local_command(["sleep", "2"], logger=log)

        # Partition destination
        run_root(
            [
                "parted",
                "-s",
                NBD_DST,
                "mklabel",
                "gpt",
                "mkpart",
                "ESP",
                "fat32",
                "1MiB",
                "513MiB",
                "set",
                "1",
                "esp",
                "on",
                "mkpart",
                "cryptroot",
                "513MiB",
                "100%",
            ],
            logger=log,
        )

        DST_ESP = f"{NBD_DST}p1"
        DST_CRYPT = f"{NBD_DST}p2"

        run_root(["mkfs.vfat", "-F32", "-n", "EFI", DST_ESP], logger=log)

        # ========== Step 3: Generate LUKS key ==========
        log.info("[3/8] Generate LUKS key")
        with open(LUKS_KEY, "wb") as f:
            result = execute_local_command(
                ["head", "-c", "32", "/dev/urandom"], logger=log, capture_output=True
            )
            f.write(result.stdout)
        os.chmod(LUKS_KEY, 0o600)

        # ========== Step 4: LUKS format and open ==========
        log.info("[4/8] LUKS format + open destination root, mkfs")

        # if integrity is enabled, add integrity options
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
            log.info("Integrity protection enabled (hmac-sha256)")
        luks_cmd.extend([DST_CRYPT, LUKS_KEY])

        run_root(luks_cmd, logger=log)

        run_root(
            ["cryptsetup", "open", DST_CRYPT, "luksroot", "--key-file", LUKS_KEY],
            logger=log,
        )

        run_root(["mkfs.ext4", "-L", "rootfs", "/dev/mapper/luksroot"], logger=log)

        # ========== Step 5: Rsync source to destination ==========
        log.info("[5/8] Rsync source root -> destination root")
        os.makedirs(DST_MNT, exist_ok=True)
        run_root(["mount", "-o", "rw", "/dev/mapper/luksroot", DST_MNT], logger=log)

        run_root(["mkdir", "-p", f"{DST_MNT}/boot/efi"], logger=log)
        run_root(["mount", DST_ESP, f"{DST_MNT}/boot/efi"], logger=log)

        run_root(
            [
                "rsync",
                "-aHAX",
                "--numeric-ids",
                "--info=progress2",
                f"{SRC_MNT}/",
                f"{DST_MNT}/",
            ],
            logger=log,
        )

        # Prepare chroot environment
        run_root(["mount", "--bind", "/dev", f"{DST_MNT}/dev"], logger=log)
        run_root(["mount", "--bind", "/proc", f"{DST_MNT}/proc"], logger=log)
        run_root(["mount", "--bind", "/sys", f"{DST_MNT}/sys"], logger=log)

        if os.path.exists("/etc/resolv.conf"):
            run_root(
                ["cp", "-f", "/etc/resolv.conf", f"{DST_MNT}/etc/resolv.conf"],
                logger=log,
                check=False,
            )

        if os.path.exists("/run/systemd/resolve"):
            os.makedirs(f"{DST_MNT}/run/systemd/resolve", exist_ok=True)
            run_root(
                [
                    "mount",
                    "--bind",
                    "/run/systemd/resolve",
                    f"{DST_MNT}/run/systemd/resolve",
                ],
                logger=log,
                check=False,
            )

        # ========== Step 6: Configure crypttab/fstab and initramfs hooks ==========
        log.info("[6/8] Write crypttab/fstab and add initramfs hook + local-top")

        # Get UUIDs
        result = run_root(["cryptsetup", "luksUUID", DST_CRYPT], logger=log)
        LUUID = result.stdout.decode().strip()
        log.info(f"LUKS UUID: {LUUID}")

        # Filesystem UUID for / (luksroot)
        result = run_root(
            ["blkid", "-s", "UUID", "-o", "value", "/dev/mapper/luksroot"],
            logger=log,
            capture_output=True,
        )
        ROOT_UUID = result.stdout.decode().strip()

        # Filesystem UUID for ESP (/boot/efi)
        result = run_root(
            ["blkid", "-s", "UUID", "-o", "value", DST_ESP],
            logger=log,
            capture_output=True,
        )
        ESP_UUID = result.stdout.decode().strip()

        # Write crypttab
        if integrity:
            luks_key_path = SIMPLICITEE_ROOT_LUKS_INTEG_KEY_PATH
        else:
            luks_key_path = SIMPLICITEE_ROOT_LUKS_KEY_PATH
        crypttab_content = (
            f"luksroot UUID={LUUID} {luks_key_path} luks,tries=1,initramfs\n"
        )
        write_root_file(
            os.path.join(DST_MNT, "etc", "crypttab"),
            crypttab_content,
            logger=log,
            mode=0o600,  # typical for crypttab
        )

        # Write fstab
        fstab_content = f"""UUID={ROOT_UUID}  /          ext4  defaults  0 1
UUID={ESP_UUID}   /boot/efi  vfat  umask=0077 0 1
"""
        write_root_file(
            os.path.join(DST_MNT, "etc", "fstab"),
            fstab_content,
            logger=log,
            mode=0o644,  # typical for fstab
        )

        # Create chroot script
        chroot_script = f"""#!/bin/bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

# Ensure initramfs tooling exists
if ! command -v update-initramfs >/dev/null 2>&1; then
  apt-get update
  apt-get install -y --no-install-recommends initramfs-tools busybox openssl ca-certificates curl
fi

# Install cryptsetup-initramfs for cryptroot scripts
if ! dpkg -l | grep -q cryptsetup-initramfs; then
  apt-get update
  apt-get install -y --no-install-recommends cryptsetup-initramfs cryptsetup-bin
fi

# Modules to include
cat >> /etc/initramfs-tools/modules <<'EOF'
# Block + SCSI for virtio-scsi root
virtio_pci
virtio_scsi
scsi_mod
sd_mod
# Filesystem
ext4
# Device-mapper + dm-crypt
dm_mod
dm_crypt
dm_integrity
# Networking for DHCP in initramfs
virtio_net
EOF

# Add SEV-guest module for SNP/SEV hardware
if [ "{hardware_type}" = "snp" ] || [ "{hardware_type}" = "sev" ] || [ "{hardware_type}" = "es" ]; then
cat >> /etc/initramfs-tools/modules <<'EOF'
# AMD SEV-SNP guest device
sev-guest
EOF
fi

if [ "{hardware_type}" = "tdx" ]; then
cat >> /etc/initramfs-tools/modules <<'EOF'
# Intel TDX guest device
tdx-guest
EOF
fi

# HOOK: copy AA/CDH + certs + configs + crypttab
install -d /etc/initramfs-tools/hooks
cat > /etc/initramfs-tools/hooks/cc-aa-cdh <<'EOF_HOOK'
#!/bin/sh
set -e
. /usr/share/initramfs-tools/hook-functions
copy_exec /usr/local/bin/attestation-agent /usr/local/bin/attestation-agent
copy_exec /usr/local/bin/confidential-data-hub /usr/local/bin/confidential-data-hub
copy_exec /usr/bin/curl /usr/bin/curl || true
copy_exec /usr/bin/openssl /usr/bin/openssl || true
if [ -d /etc/ssl/certs ]; then
  mkdir -p "${{DESTDIR}}/etc/ssl/certs"
  cp -a /etc/ssl/certs/* "${{DESTDIR}}/etc/ssl/certs/" || true
fi
# Copy crypttab and fstab into initramfs (required for cryptsetup and mounting)
if [ -f /etc/crypttab ]; then
  mkdir -p "${{DESTDIR}}/etc"
  cp /etc/crypttab "${{DESTDIR}}/etc/crypttab"
fi
if [ -f /etc/fstab ]; then
  mkdir -p "${{DESTDIR}}/etc"
  cp /etc/fstab "${{DESTDIR}}/etc/fstab"
fi
[ -f /opt/guest-conf/aa.toml  ] && {{ mkdir -p "${{DESTDIR}}/opt/guest-conf"; cp /opt/guest-conf/aa.toml  "${{DESTDIR}}/opt/guest-conf/"; }}
if [ -f /opt/guest-conf/cdh.toml ]; then
    mkdir -p "${{DESTDIR}}/opt/guest-conf"
    cp /opt/guest-conf/cdh.toml "${{DESTDIR}}/opt/guest-conf/"
    echo "" >> "${{DESTDIR}}/opt/guest-conf/cdh.toml"
    echo "[[credentials]]" >> "${{DESTDIR}}/opt/guest-conf/cdh.toml"
    echo "path = \\"{luks_key_path}\\"" >> "${{DESTDIR}}/opt/guest-conf/cdh.toml"
    echo "resource_uri = \\"kbs:///{KBS_RESOURCE}\\"" >> "${{DESTDIR}}/opt/guest-conf/cdh.toml"
fi
EOF_HOOK
chmod +x /etc/initramfs-tools/hooks/cc-aa-cdh

# local-top: fetch LUKS key via CDH
install -d /etc/initramfs-tools/scripts/local-top
cat > /etc/initramfs-tools/scripts/local-top/20-kbs-luks <<'EOF_TOP'
#!/bin/sh
PREREQ=""
prereqs(){{ echo "$PREREQ"; }}
case "$1" in prereqs) prereqs; exit 0;; esac
. /scripts/functions

# Mount configfs for TDX guest driver if needed
if [ "{hardware_type}" = "tdx" ]; then
  mount -t configfs configfs /sys/kernel/config 2>/dev/null || true
fi

# Bring up DHCP (needs klibc-utils)
command -v ipconfig >/dev/null 2>&1 && ipconfig -t 25 || true
# Dynamically discover interfaces at runtime (not build time!)
for iface in /sys/class/net/*; do
  [ -e "$iface" ] || continue
  iface_name=$(basename "$iface")
  [ "$iface_name" = "lo" ] && continue
  ipconfig -c dhcp "$iface_name"
done
sleep 5

KEY_PATH="{luks_key_path}"
AA_CFG="/opt/guest-conf/aa.toml"
CDH_CFG="/opt/guest-conf/cdh.toml"
LOG="/run/cdh-key.log"
MIN_BYTES=32
TIMEOUT=60

if [ -x /usr/local/bin/attestation-agent ]; then
  /usr/local/bin/attestation-agent --config-file "$AA_CFG" &
fi
# wait a bit for AA to start
sleep 3
if [ -x /usr/local/bin/confidential-data-hub ]; then
  /usr/local/bin/confidential-data-hub -c "$CDH_CFG" >>"$LOG" 2>&1 &
fi

# BLOCK until the key file exists and is non-empty
t=0
while [ "$t" -lt "$TIMEOUT" ]; do
  if [ -s "$KEY_PATH" ] && [ "$(stat -c%s "$KEY_PATH" 2>/dev/null || echo 0)" -ge "$MIN_BYTES" ]; then
    chmod 600 "$KEY_PATH"
    exit 0
  fi
  sleep 1
  t=$((t+1))
done
echo "cdh-key: timeout waiting for $KEY_PATH" >>"$LOG"
exit 0
EOF_TOP
chmod +x /etc/initramfs-tools/scripts/local-top/20-kbs-luks

KVER="$(ls /lib/modules | sort -V | tail -1)"
sed -i 's/^#\\?COMPRESS=.*/COMPRESS=none/' /etc/initramfs-tools/initramfs.conf
update-initramfs -c -k "$KVER"
cp "/boot/initrd.img-$KVER" /initramfs.cpio
echo "$KVER" > /kernel.version
"""

        chroot_script_path = f"{DST_MNT}/tmp/setup_initramfs.sh"
        write_root_file(
            chroot_script_path,
            chroot_script,
            logger=log,
            mode=0o755,  # executable script
        )

        # Execute chroot script
        run_root(["chroot", DST_MNT, "/tmp/setup_initramfs.sh"], logger=log)

        # Get kernel version from destination
        with open(f"{DST_MNT}/kernel.version") as f:
            KVER_DST = f.read().strip()

        log.info(f"Destination kernel version: {KVER_DST}")

        # List boot contents
        log.info(f"Listing {DST_MNT}/boot contents:")
        result = execute_local_command(
            ["ls", "-l", f"{DST_MNT}/boot"], logger=log, check=False
        )

        # ========== Step 7 & 8: Copy artifacts ==========
        log.info("[7/8] Copying kernel and initramfs artifacts")

        kernel_src = f"{DST_MNT}/boot/vmlinuz-{KVER_DST}"
        initramfs_src = f"{DST_MNT}/initramfs.cpio"
        if integrity:
            kernel_dst = os.path.join(
                SIMPLICITEE_STEPS_FOLDER, step_name, SIMPLICITEE_INTEG_DIRECT_KERNEL
            )
            initramfs_dst = os.path.join(
                SIMPLICITEE_STEPS_FOLDER, step_name, SIMPLICITEE_INTEG_DIRECT_INITRD
            )
        else:
            kernel_dst = os.path.join(
                SIMPLICITEE_STEPS_FOLDER, step_name, SIMPLICITEE_ENC_DIRECT_KERNEL
            )
            initramfs_dst = os.path.join(
                SIMPLICITEE_STEPS_FOLDER, step_name, SIMPLICITEE_ENC_DIRECT_INITRD
            )

        # chmod 644 for kernel and initramfs
        chmod_root(kernel_src, 0o644, logger=log)
        chmod_root(initramfs_src, 0o644, logger=log)

        execute_local_command(["cp", kernel_src, kernel_dst], logger=log)
        execute_local_command(["cp", initramfs_src, initramfs_dst], logger=log)

        log.info("[8/8] Encryption complete!")
        log.info(f"Encrypted image: {DEST_IMG}")
        log.info(f"Kernel: {kernel_dst}")
        log.info(f"Initramfs: {initramfs_dst}")
        log.info(f"LUKS UUID: {LUUID}")

        # When is all ok provision the KBS and update configuration file
        log.info("Provisioning LUKS key to KBS")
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
            KBS_RESOURCE,
            "--resource-file",
            LUKS_KEY,
        ]
        execute_local_command(kbs_cmd, logger=log)

        # update the configuration file luksUUID field
        log.info("Updating configuration file with LUKS UUID")
        if integrity:
            cfg = mgr.update("vm.luksUUID_integrity", LUUID)
        else:
            cfg = mgr.update("vm.luksUUID", LUUID)

    log.info("Cleanup completed successfully")
