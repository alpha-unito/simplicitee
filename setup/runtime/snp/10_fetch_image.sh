#!/usr/bin/env bash
set -euo pipefail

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

# --- helpers (put these near the top, after your need/need_root) ---
version_lt() { dpkg --compare-versions "$1" lt "$2"; }
e2fsck_ver() { e2fsck -V 2>&1 | head -n1 | sed -n 's/.* \([0-9.]\+\).*/\1/p'; }
is_mounted() { findmnt -n -o TARGET --source "$1" >/dev/null 2>&1; }
has_orphan_file() { sudo dumpe2fs -h "$1" 2>/dev/null | grep -qi '\borphan_file\b'; }

run_e2fs_host() {
  sudo e2fsck -f -y "$1"
  sudo resize2fs "$1"
}

run_e2fs_container() {
  local dev="$1"
  local image="${E2FSPROGS_IMAGE:-ubuntu:24.04}"  # ships e2fsprogs >= 1.47
  need docker
  log_warn "Using $image for newer e2fsprogs to handle modern ext4 features"
  sudo docker run --rm --privileged --pid=host -v /dev:/dev "$image" \
    bash -lc 'apt-get update >/dev/null &&
              apt-get install -y e2fsprogs >/dev/null &&
              e2fsck -f -y '"$dev"' &&
              resize2fs '"$dev"
}

safe_e2fs_grow() {
  local part="$1"
  # refuse if mounted
  if is_mounted "$part"; then
    die "Refusing to run e2fsck/resize2fs: $part is mounted"
  fi

  # try host tools first
  set +e
  host_out=$(run_e2fs_host "$part" 2>&1); host_rc=$?
  set -e
  if [ $host_rc -eq 0 ]; then
    log_info "Host e2fsprogs succeeded"
    return 0
  fi

  # detect "too old" cases
  if echo "$host_out" | grep -qi 'unsupported feature\|Get a newer version'; then
    :
  else
    # Maybe the host resize failed for another reason—surface it.
    echo "$host_out" 1>&2
    die "e2fsck/resize2fs failed on host"
  fi

  # version gate: if ext4 has orphan_file and host e2fsck < 1.47, use container
  ver=$(e2fsck_ver || echo 0)
  if has_orphan_file "$part" && version_lt "$ver" 1.47; then
    run_e2fs_container "$part"
  else
    # Even if version check didn’t trigger, explicit error asked for newer tools—use container anyway.
    run_e2fs_container "$part"
  fi
}
# --- end helpers ---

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

case "${ROOT_FSTYPE:-}" in
  ext4|"")
    log_info "Running e2fsck + resize2fs on $ROOT_PART..."
    safe_e2fs_grow "$ROOT_PART"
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

# Move the image to system target dir
log_info "Moving image to $SYSTEM_TARGET_DIR/runtime/nocc/base_image.qcow2"
sudo mkdir -p "$SYSTEM_TARGET_DIR/runtime/nocc"
sudo mv $OUT "$SYSTEM_TARGET_DIR/runtime/nocc/base_image.qcow2"