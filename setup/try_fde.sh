#!/bin/bash
set -euo pipefail

### ---------- CONFIG ----------
SRC_IMG="${SRC_IMG:-/home/ubuntu/.simplicitee/steps/fde_nocc/image.qcow2}"
DST_IMG="${DST_IMG:-/home/ubuntu/.simplicitee/steps/fde_nocc/enc.qcow2}"
ART_DIR="${ART_DIR:-/home/ubuntu/.simplicitee/steps/fde_nocc/artifacts}"
NBD_SRC="${NBD_SRC:-/dev/nbd0}"
NBD_DST="${NBD_DST:-/dev/nbd1}"
LUKS_KEY="${LUKS_KEY:-/home/ubuntu/.simplicitee/steps/fde_nocc/luks-root.key}"
VBYTES="$(qemu-img info --output=json "$SRC_IMG" | sed -n 's/.*"virtual-size":\s*\([0-9]\+\).*/\1/p')"
SRC_MNT="/mnt/src"
DST_MNT="/mnt/dst"

KBS_RESOURCE="${KBS_RESOURCE:-keys/nocc/luks-root-key}"
LUKS_KEY_PATH="/run/confidential-containers/cdh/luks-root-key"
### ----------------------------

mkdir -p "$ART_DIR"
sudo chmod 777 "$ART_DIR"

need() { command -v "$1" >/dev/null 2>&1 || { echo "Missing required tool: $1" >&2; exit 1; }; }
need qemu-nbd; need parted; need fdisk; need blkid; need rsync; need cryptsetup

[[ $EUID -eq 0 ]] || { echo "Run as root." >&2; exit 1; }

cleanup() {
  set +e
  echo "[*] Cleanup…"
  mountpoint -q "$SRC_MNT/boot/efi" && umount -R "$SRC_MNT/boot/efi"
  mountpoint -q "$SRC_MNT/boot"     && umount -R "$SRC_MNT/boot"
  mountpoint -q "$SRC_MNT"          && umount -R "$SRC_MNT"
  mountpoint -q "$DST_MNT/boot/efi" && umount -R "$DST_MNT/boot/efi"
  mountpoint -q "$DST_MNT/dev"      && umount -R "$DST_MNT/dev"
  mountpoint -q "$DST_MNT/proc"     && umount -R "$DST_MNT/proc"
  mountpoint -q "$DST_MNT/sys"      && umount -R "$DST_MNT/sys"
  mountpoint -q "$DST_MNT/run/systemd/resolve" && umount -R "$DST_MNT/run/systemd/resolve"
  mountpoint -q "$DST_MNT"          && umount -R "$DST_MNT"
  cryptsetup status luksroot >/dev/null 2>&1 && cryptsetup close luksroot
  qemu-nbd -d "$NBD_SRC" >/dev/null 2>&1 || true
  qemu-nbd -d "$NBD_DST" >/dev/null 2>&1 || true
  # Only remove directories if they are not mountpoints
  if [[ -d /mnt/src ]] && ! mountpoint -q /mnt/src; then
    rm -rf /mnt/src 2>/dev/null || true
  fi
  if [[ -d /mnt/dst ]] && ! mountpoint -q /mnt/dst; then
    rm -rf /mnt/dst 2>/dev/null || true
  fi
}
trap cleanup EXIT

echo "[1/8] Attach source image (RO) and mount…"
modprobe nbd max_part=32
qemu-nbd -d "$NBD_SRC" >/dev/null 2>&1 || true
qemu-nbd -c "$NBD_SRC" "$SRC_IMG"
sleep 2

fd_src="$(fdisk -l "$NBD_SRC")" || { echo "$fd_src"; exit 1; }
SRC_ROOT="$(awk '$1 ~ /^\/dev\/nbd/ {t=""; for(i=6;i<=NF;i++) t=t $i (i<NF?" ":""); if(t ~ /(EFI|BIOS boot|Microsoft|extended|swap|LVM|RAID)/) next; if($4+0>max){max=$4+0; r=$1}} END{print r}' <<<"$fd_src")"
SRC_ESP="$(awk '$0 ~ /EFI System/ {print $1; exit}' <<<"$fd_src")"
[[ -b "$SRC_ROOT" ]] || { echo "Could not find source root partition"; exit 1; }

mkdir -p "$SRC_MNT"
mount -o ro "$SRC_ROOT" "$SRC_MNT"
if [[ -n "${SRC_ESP:-}" ]]; then
  if [[ ! -d "$SRC_MNT/boot/efi" ]]; then
    mount -o remount,rw "$SRC_MNT"
    mkdir -p "$SRC_MNT/boot/efi"
    mount -o remount,ro "$SRC_MNT"
  fi
  mount -o ro "$SRC_ESP" "$SRC_MNT/boot/efi" || true
fi

# Mount source /boot if it exists as a separate partition
if [[ -f "$SRC_MNT/etc/fstab" ]]; then
  src_boot_spec="$(awk '$1 !~ /^#/ && $2=="/boot" {print $1; exit}' "$SRC_MNT/etc/fstab" || true)"
  if [[ -n "$src_boot_spec" ]]; then
    case "$src_boot_spec" in
      UUID=*)
        boot_uuid="${src_boot_spec#UUID=}"
        SRC_BOOT="$(blkid -l -t UUID="$boot_uuid" -o device | head -n1)"
        ;;
      LABEL=*)
        boot_label="${src_boot_spec#LABEL=}"
        SRC_BOOT="$(blkid -l -t LABEL="$boot_label" -o device | head -n1)"
        ;;
      /dev/*)
        SRC_BOOT="$src_boot_spec"
        ;;
    esac
    if [[ -b "$SRC_BOOT" ]]; then
      mkdir -p "$SRC_MNT/boot"
      mount -o ro "$SRC_BOOT" "$SRC_MNT/boot"
    fi
  fi
fi

# Sanity: AA + CDH must exist; we DO NOT write to /mnt/src
chroot "$SRC_MNT" bash -c 'test -x /usr/local/bin/attestation-agent && test -x /usr/local/bin/confidential-data-hub' \
  || { echo "AA or CDH not found in /usr/local/bin inside source image." >&2; exit 1; }

# Grab kernel version from source to copy kernel later (RO)
KVER_SRC="$(chroot "$SRC_MNT" bash -lc 'ls /lib/modules | sort -V | tail -1')"
[[ -n "$KVER_SRC" ]] || { echo "Could not detect kernel in source image"; exit 1; }

echo "[2/8] Create destination encrypted qcow2 (ESP + LUKS root)…"
qemu-img create -f qcow2 "$DST_IMG" "$VBYTES"

qemu-nbd -d "$NBD_DST" >/dev/null 2>&1 || true
qemu-nbd -c "$NBD_DST" "$DST_IMG"
sleep 2

parted -s "$NBD_DST" mklabel gpt \
  mkpart ESP fat32 1MiB 513MiB set 1 esp on \
  mkpart cryptroot 513MiB 100%
DST_ESP="${NBD_DST}p1"; DST_CRYPT="${NBD_DST}p2"
mkfs.vfat -F32 -n EFI "$DST_ESP"

echo "[3/8] Generate LUKS key and provision to KBS…"
head -c 32 /dev/urandom > "$LUKS_KEY"
chmod 600 "$LUKS_KEY"
# Your own KBS client (kept as you wrote it)
sudo /home/ubuntu/.simplicitee/attestation/trustee/target/release/kbs-client \
  --url http://127.0.0.1:8080 \
  config --auth-private-key /home/ubuntu/.simplicitee/attestation/trustee/kbs/config/private.key \
  set-resource --path "$KBS_RESOURCE" --resource-file "$LUKS_KEY"

echo "[4/8] LUKS format + open DEST root, mkfs…"
cryptsetup luksFormat --type luks2 \
  --cipher aes-xts-plain64 --key-size 512 \
  --batch-mode "$DST_CRYPT" "$LUKS_KEY"
cryptsetup open "$DST_CRYPT" luksroot --key-file "$LUKS_KEY"
mkfs.ext4 -L rootfs /dev/mapper/luksroot

echo "[5/8] Rsync source root -> destination root…"
mkdir -p "$DST_MNT"
mount -o rw /dev/mapper/luksroot "$DST_MNT"
mkdir -p "$DST_MNT/boot/efi"
mount "$DST_ESP" "$DST_MNT/boot/efi"
# Verify mount is writable
touch "$DST_MNT/.write-test" && rm -f "$DST_MNT/.write-test" || { echo "ERROR: $DST_MNT is read-only!"; exit 1; }
rsync -aHAX --numeric-ids "$SRC_MNT/" "$DST_MNT/"

# Prepare chroot env in DEST (for update-initramfs)
mount --bind /dev  "$DST_MNT/dev"
mount --bind /proc "$DST_MNT/proc"
mount --bind /sys  "$DST_MNT/sys"
if [[ -f /etc/resolv.conf ]]; then cp -f /etc/resolv.conf "$DST_MNT/etc/resolv.conf"; fi
if [[ -d /run/systemd/resolve ]]; then
  mkdir -p "$DST_MNT/run/systemd/resolve"
  mount --bind /run/systemd/resolve "$DST_MNT/run/systemd/resolve"
fi

echo "[6/8] Write crypttab/fstab in DEST and add initramfs hook + local-top (DEST only)…"
LUUID="$(cryptsetup luksUUID "$DST_CRYPT")"
# print LUKS UUID
echo "[*] LUKS UUID: $LUUID"
ROOT_UUID="$(blkid -s UUID -o value /dev/mapper/luksroot)"
ESP_UUID="$(blkid -s UUID -o value "$DST_ESP")"
cat > "$DST_MNT/etc/crypttab" <<EOF
# luksroot UUID=$LUUID $LUKS_KEY_PATH luks,tries=1
luksroot UUID=$LUUID $LUKS_KEY_PATH luks,tries=1,initramfs
EOF
cat > "$DST_MNT/etc/fstab" <<EOF
UUID=$ROOT_UUID  /          ext4  defaults  0 1
UUID=$ESP_UUID   /boot/efi  vfat  umask=0077 0 1
EOF

chroot "$DST_MNT" bash -eux <<CH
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
# AMD SEV-SNP guest device
# sev-guest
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
# Networking for DHCP in initramfs
virtio_net
EOF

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
  mkdir -p "\${DESTDIR}/etc/ssl/certs"
  cp -a /etc/ssl/certs/* "\${DESTDIR}/etc/ssl/certs/" || true
fi
# Copy crypttab and fstab into initramfs (required for cryptsetup and mounting)
if [ -f /etc/crypttab ]; then
  mkdir -p "\${DESTDIR}/etc"
  cp /etc/crypttab "\${DESTDIR}/etc/crypttab"
fi
if [ -f /etc/fstab ]; then
  mkdir -p "\${DESTDIR}/etc"
  cp /etc/fstab "\${DESTDIR}/etc/fstab"
fi
[ -f /opt/guest-conf/aa.toml  ] && { mkdir -p "\${DESTDIR}/opt/guest-conf"; cp /opt/guest-conf/aa.toml  "\${DESTDIR}/opt/guest-conf/"; }
if [ -f /opt/guest-conf/cdh.toml ]; then
  mkdir -p "\${DESTDIR}/opt/guest-conf"
  cp /opt/guest-conf/cdh.toml "\${DESTDIR}/opt/guest-conf/"
cat >> "\${DESTDIR}/opt/guest-conf/cdh.toml" <<EOF

[[credentials]]
path = "__LUKS_KEY_PATH__"
resource_uri = "kbs:///__KBS_RESOURCE__"
EOF
fi
EOF_HOOK
sed -i "s|__LUKS_KEY_PATH__|$LUKS_KEY_PATH|g" /etc/initramfs-tools/hooks/cc-aa-cdh
sed -i "s|__KBS_RESOURCE__|$KBS_RESOURCE|g" /etc/initramfs-tools/hooks/cc-aa-cdh
chmod +x /etc/initramfs-tools/hooks/cc-aa-cdh

# local-top: fetch LUKS key via CDH
install -d /etc/initramfs-tools/scripts/local-top
cat > /etc/initramfs-tools/scripts/local-top/20-kbs-luks <<'EOF_TOP'
#!/bin/sh
PREREQ=""
prereqs(){ echo "\$PREREQ"; }
case "\$1" in prereqs) prereqs; exit 0;; esac
. /scripts/functions

# Bring up DHCP (needs klibc-utils)
command -v ipconfig >/dev/null 2>&1 && ipconfig -t 25 || true
# Dynamically discover interfaces at runtime (not build time!)
for iface in /sys/class/net/*; do
  [ -e "\$iface" ] || continue
  iface_name=\$(basename "\$iface")
  [ "\$iface_name" = "lo" ] && continue
  ipconfig -c dhcp "\$iface_name"
done
sleep 5

KEY_PATH="__LUKS_KEY_PATH__"
AA_CFG="/opt/guest-conf/aa.toml"
CDH_CFG="/opt/guest-conf/cdh.toml"
LOG="/run/cdh-key.log"
MIN_BYTES=32
TIMEOUT=60

if [ -x /usr/local/bin/attestation-agent ]; then
  /usr/local/bin/attestation-agent --config-file "\$AA_CFG" &
fi
# wait a bit for AA to start
sleep 3
if [ -x /usr/local/bin/confidential-data-hub ]; then
  /usr/local/bin/confidential-data-hub -c "\$CDH_CFG" >>"\$LOG" 2>&1 &
fi

# BLOCK until the key file exists and is non-empty
t=0
while [ "\$t" -lt "\$TIMEOUT" ]; do
  if [ -s "\$KEY_PATH" ] && [ "\$(stat -c%s "\$KEY_PATH" 2>/dev/null || echo 0)" -ge "\$MIN_BYTES" ]; then
    chmod 600 "\$KEY_PATH"
    exit 0
  fi
  sleep 1
  t=\$((t+1))
done
echo "cdh-key: timeout waiting for \$KEY_PATH" >>"\$LOG"
exit 0
EOF_TOP
sed -i "s|__LUKS_KEY_PATH__|$LUKS_KEY_PATH|g" /etc/initramfs-tools/scripts/local-top/20-kbs-luks
chmod +x /etc/initramfs-tools/scripts/local-top/20-kbs-luks

KVER="\$(ls /lib/modules | sort -V | tail -1)"
sed -i 's/^#\?COMPRESS=.*/COMPRESS=none/' /etc/initramfs-tools/initramfs.conf
update-initramfs -c -k "\$KVER"
cp "/boot/initrd.img-\$KVER" /initramfs.cpio.gz
echo "\$KVER" > /kernel.version
CH

KVER_DST="$(cat "$DST_MNT/kernel.version")"

# print ls of $DST_MNT/boot
echo "[*] Listing $DST_MNT/boot contents:"
ls -l "$DST_MNT/boot"

# Copy kernel from DEST (safer match) and final initramfs
cp "$DST_MNT/boot/vmlinuz-$KVER_DST" "$ART_DIR/vmlinuz-$KVER_DST"
cp "$DST_MNT/initramfs.cpio.gz"       "$ART_DIR/initramfs.cpio.gz"

echo "[7/8] Detach and clean…"
# (cleanup trap will unmount/close devices)

echo "[8/8] Done."
echo "  Encrypted image : $DST_IMG"
echo "  Kernel          : $ART_DIR/vmlinuz-$KVER_DST"
echo "  Initramfs       : $ART_DIR/initramfs.cpio.gz"
echo "  LUKS UUID       : $LUUID"
echo
echo "QEMU -append example:"
echo "  console=ttyS0 ip=dhcp cryptdevice=UUID=$LUUID:luksroot root=/dev/mapper/luksroot rw rootdelay=5"