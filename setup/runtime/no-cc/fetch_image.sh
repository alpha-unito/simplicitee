#!/usr/bin/env bash
set -euo pipefail
# curl -L https://cloud-images.ubuntu.com/plucky/current/plucky-server-cloudimg-amd64.img -o /home/lbrescia/simplicitee/setup/runtime/no-cc/target/plucky-cloud.img

# Load common
source "$(dirname -- "${BASH_SOURCE[0]}")/../../common/base.sh"
need_root

# -------------------------------------------------------------------
# Inputs (override via env)
# -------------------------------------------------------------------
TARGET_DIR="${TARGET_DIR:-$(pwd)/target}"
ISO_NAME="${ISO_NAME:-plucky-cloud.img}"
OUT="${OUT:-$TARGET_DIR/$ISO_NAME}"
URL="${URL:-https://cloud-images.ubuntu.com/plucky/current/plucky-server-cloudimg-amd64.img}"
SIZE_GB="${SIZE_GB:-50}"           # final desired image size in GB
NBD_DEV="${NBD_DEV:-/dev/nbd1}"    # which /dev/nbdX to use
# -------------------------------------------------------------------

# If $1 is "clean", remove iso image and exit
if [[ "${1:-}" == "clean" ]]; then
  log_info "Removing iso image %s" "$OUT"
  sudo rm -f "$OUT"
  exit 0
fi

need curl
need qemu-img
need qemu-nbd
need fdisk
need awk
need blkid
need growpart
need e2fsck
need resize2fs
command -v partprobe >/dev/null 2>&1 || true

cleanup() {
  set +e
  [[ -n "${NBD_DEV:-}" ]] && sudo qemu-nbd -d "$NBD_DEV" >/dev/null 2>&1 || true
}
trap cleanup EXIT

# Download the base cloud image if missing
if [ ! -f "$OUT" ]; then
  log_info "Downloading Ubuntu Plucky cloud image..."
  mkdir -p "$TARGET_DIR"
  curl -L "$URL" -o "$OUT"
else
  log_info "Image already exist: $OUT"
  exit 0
fi

# Show original size
log_info "Original image info:"
qemu-img info "$OUT"

# Resize the qcow2 container
log_info "Resizing image container to ${SIZE_GB}G"
qemu-img resize "$OUT" "${SIZE_GB}G"

# Safely detach any already-connected NBDs
log_info "Cleaning up any connected NBD devices"
sudo modprobe nbd max_part=32
for nbd in /dev/nbd*; do
  [ -b "$nbd" ] && sudo qemu-nbd -d "$nbd" >/dev/null 2>&1 || true
done

sudo qemu-nbd -c "$NBD_DEV" "$OUT"
command -v partprobe >/dev/null 2>&1 && sudo partprobe "$NBD_DEV" || true
sleep 1

# Determine root and EFI partitions from fdisk output (pick largest non-EFI Linux FS)
fd_out="$(sudo fdisk -l "$NBD_DEV")" || die "fdisk failed on $NBD_DEV"
ROOT_PART="$(
  awk '
    $1 ~ /^\/dev\/nbd/ {
      # Columns: Device Start End Sectors Size Type...
      type=""; for (i=6; i<=NF; i++) type = type $i (i<NF ? " " : "")
      if (type ~ /(EFI|BIOS boot|Microsoft|extended|swap|LVM|RAID)/) next
      sectors = $4 + 0
      if (sectors > max) { max=sectors; root=$1 }
    }
    END { if (root!="") print root; }
  ' <<<"$fd_out"
)"
[[ -n "$ROOT_PART" && -b "$ROOT_PART" ]] || { echo "$fd_out"; die "Could not determine root partition"; }
log_info "Root partition: $ROOT_PART"

ROOT_FSTYPE="$(sudo blkid -o value -s TYPE "$ROOT_PART" || true)"
log_info "Root filesystem type (detected): ${ROOT_FSTYPE:-unknown}"

# Grow the partition to fill the enlarged device
PARTNUM="$(sed -E 's|.*/nbd[0-9]+p([0-9]+)$|\1|' <<<"$ROOT_PART")"
[[ "$PARTNUM" =~ ^[0-9]+$ ]] || die "Could not parse partition number from $ROOT_PART"

log_info "Growing partition ${NBD_DEV}p${PARTNUM} with growpart..."
sudo growpart "$NBD_DEV" "$PARTNUM" || die "growpart failed"
command -v partprobe >/dev/null 2>&1 && sudo partprobe "$NBD_DEV" || true
sleep 1

# Grow filesystem (ext4 offline). XFS/Btrfs require online grow inside the guest.
case "${ROOT_FSTYPE:-}" in
  ext4|"")
    log_info "Running e2fsck + resize2fs on $ROOT_PART..."
    sudo e2fsck -f -y "$ROOT_PART" || true
    sudo resize2fs "$ROOT_PART"
    ;;
  xfs|btrfs)
    log_warn "$ROOT_FSTYPE cannot be grown offline. The partition was expanded but you must grow the filesystem inside the guest after first boot."
    ;;
  *)
    log_warn "Unknown FS '$ROOT_FSTYPE'. Partition expanded; skip FS grow."
    ;;
esac

# Detach
sudo qemu-nbd -d "$NBD_DEV" || true

# Show final info
log_info "Final image info:"
qemu-img info "$OUT"

log_info "Cloud image ready at $OUT (container: ${SIZE_GB}G)"
if [[ "${ROOT_FSTYPE:-}" == "ext4" || -z "${ROOT_FSTYPE:-}" ]]; then
  log_info "Root partition and ext4 filesystem grown offline."
else
  log_warn "Filesystem grow still needed inside guest for $ROOT_FSTYPE (e.g., xfs_growfs or btrfs resize)."
fi
