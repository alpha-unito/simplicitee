#!/bin/bash
set -euo pipefail

# Load common
source "$(dirname -- "${BASH_SOURCE[0]}")/../common/base.sh"
OUT="$SIMPLICITEE_IMAGES_DIR/$SIMPLICITEE_IMAGE_NAME"

fetch() {
  URL="${URL:-https://cloud-images.ubuntu.com/plucky/current/plucky-server-cloudimg-amd64.img}"
  need curl
  # Download the base cloud image if missing
  if [ ! -f "$OUT" ]; then
    log_info "Downloading cloud image from $URL"
    curl -L "$URL" -o "$OUT"
  else
    log_info "Image already exist: $OUT"
  fi
}

# --- helpers for growing image safely ---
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

grow() {
  SIZE_GB="${SIZE_GB:-30}" # final desired image size in GB
  NBD_DEV="${NBD_DEV:-/dev/nbd1}" # which /dev/nbdX to use
  # tools needed
  need_root
  need qemu-img
  need qemu-nbd
  need fdisk
  need awk
  need blkid
  need growpart
  need e2fsck
  need resize2fs
  command -v partprobe >/dev/null 2>&1 || true

  # print info
  log_info "Original image info:"
  qemu-img info "$OUT"
  log_info "Resizing image container to ${SIZE_GB}G"
  qemu-img resize "$OUT" "${SIZE_GB}G"

  # detach any already-connected NBDs
  log_info "Cleaning up any connected NBD devices"
  sudo modprobe nbd max_part=32
  for nbd in /dev/nbd*; do
    [ -b "$nbd" ] && sudo qemu-nbd -d "$nbd" >/dev/null 2>&1 || true
  done

  sudo qemu-nbd -c "$NBD_DEV" "$OUT"
  command -v partprobe >/dev/null 2>&1 && sudo partprobe "$NBD_DEV" || true
  sleep 1

  # determine root and EFI partitions from fdisk output (pick largest non-EFI Linux FS)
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

  # grow the partition to fill the enlarged device
  PARTNUM="$(sed -E 's|.*/nbd[0-9]+p([0-9]+)$|\1|' <<<"$ROOT_PART")"
  [[ "$PARTNUM" =~ ^[0-9]+$ ]] || die "Could not parse partition number from $ROOT_PART"
  log_info "Growing partition ${NBD_DEV}p${PARTNUM} with growpart"
  sudo growpart "$NBD_DEV" "$PARTNUM" || die "growpart failed"
  command -v partprobe >/dev/null 2>&1 && sudo partprobe "$NBD_DEV" || true
  sleep 1

  case "${ROOT_FSTYPE:-}" in
    ext4|"")
      log_info "Running e2fsck + resize2fs on $ROOT_PART"
      safe_e2fs_grow "$ROOT_PART"
      ;;
    xfs|btrfs)
      log_warn "$ROOT_FSTYPE cannot be grown offline. The partition was expanded but you must grow the filesystem inside the guest after first boot."
      ;;
    *)
      log_warn "Unknown FS '$ROOT_FSTYPE'. Partition expanded; skip FS grow."
      ;;
  esac

  # detach and show final info
  sudo qemu-nbd -d "$NBD_DEV" || true
  log_info "Final image info:"
  qemu-img info "$OUT"
  log_info "Cloud image ready at $OUT (container: ${SIZE_GB}G)"
  if [[ "${ROOT_FSTYPE:-}" == "ext4" || -z "${ROOT_FSTYPE:-}" ]]; then
    log_info "Root partition and ext4 filesystem grown offline."
  else
    log_warn "Filesystem grow still needed inside guest for $ROOT_FSTYPE (e.g., xfs_growfs or btrfs resize)."
  fi
}

bake() {
  TARGET_TEE="${TARGET_TEE:-""}"
  if [[ ! " ${SIMPLICITEE_TARGET_TEES[@]} " =~ " $TARGET_TEE " ]]; then
    log_error "Available target TEEs:"
    for tee in "${SIMPLICITEE_TARGET_TEES[@]}"; do
      log_error " - $tee"
    done
    exit 1
  fi
  log_info "Baking image for target TEE: $TARGET_TEE"
  ${BASE_TEE_DIR}/${TARGET_TEE}.sh bake
}

shrink() {
  TARGET_TEE="${TARGET_TEE:-""}"
  if [[ ! " ${SIMPLICITEE_TARGET_TEES[@]} " =~ " $TARGET_TEE " ]]; then
    log_error "Available target TEEs:"
    for tee in "${SIMPLICITEE_TARGET_TEES[@]}"; do
      log_error " - $tee"
    done
    exit 1
  fi
  
  # Determine the image path based on TARGET_TEE
  case "$TARGET_TEE" in
    nocc)
      OUT="${SIMPLICITEE_NOCC_DIR}/${SIMPLICITEE_IMAGE_NAME}"
      ;;
    snp)
      OUT="${SIMPLICITEE_SNP_DIR}/${SIMPLICITEE_IMAGE_NAME}"
      ;;
    sev)
      OUT="${SIMPLICITEE_SEV_DIR}/${SIMPLICITEE_IMAGE_NAME}"
      ;;
    es)
      OUT="${SIMPLICITEE_ES_DIR}/${SIMPLICITEE_IMAGE_NAME}"
      ;;
    tdx)
      OUT="${SIMPLICITEE_TDX_DIR}/${SIMPLICITEE_IMAGE_NAME}"
      ;;
    *)
      die "Unknown TARGET_TEE: $TARGET_TEE"
      ;;
  esac

  NBD_DEV="${NBD_DEV:-/dev/nbd1}"
  MNT=""
  ROOT_MOUNTED=0

  need_root
  need qemu-nbd
  need qemu-img
  need zerofree

  if [[ ! -f "$OUT" ]]; then
    die "Output file $OUT does not exist. Run 'bake' first."
  fi

  log_info "Shrinking image for target TEE: $TARGET_TEE"
  log_info "Starting shrink process for $OUT"
  
  # Get initial size
  INITIAL_SIZE=$(du -h "$OUT" | cut -f1)
  log_info "Initial physical size: $INITIAL_SIZE"

  # clean nbd and attach the image
  sudo modprobe nbd max_part=32
  log_info "Cleaning up any connected NBD devices"
  for nbd in /dev/nbd*; do
    [ -b "$nbd" ] && sudo qemu-nbd -d "$nbd" >/dev/null 2>&1 || true
  done
  log_info "Attaching image $OUT to $NBD_DEV"
  sudo qemu-nbd -c "$NBD_DEV" "$OUT"
  sleep 2

  # derive ROOT and ESP from `fdisk -l`
  fd_out="$(sudo fdisk -l "$NBD_DEV")" || die "fdisk failed on $NBD_DEV"
  ROOT_PART="$(
    awk '
      $1 ~ /^\/dev\/nbd/ {
        type=""; for (i=6; i<=NF; i++) type = type $i (i<NF ? " " : "")
        if (type ~ /(EFI|BIOS boot|Microsoft|extended|swap|LVM|RAID)/) next
        sectors = $4 + 0
        if (sectors > max) { max=sectors; root=$1 }
      }
      END { if (root!="") print root; }
    ' <<<"$fd_out"
  )"
  ESP_PART="$(
    awk '$1 ~ /^\/dev\/nbd/ && $0 ~ /EFI System/ { print $1; exit }' <<<"$fd_out"
  )"
  [[ -n "$ROOT_PART" && -b "$ROOT_PART" ]] || die "Could not determine root partition"

  ROOT_FSTYPE="$(sudo blkid -o value -s TYPE "$ROOT_PART" || true)"
  log_info "Root partition: $ROOT_PART (FS: ${ROOT_FSTYPE:-unknown})"

  # Zero free space on root partition
  log_info "Zeroing free space on root partition (this may take a while)"
  if [[ "$ROOT_FSTYPE" == "ext"* ]]; then
    # For ext2/3/4, use zerofree (requires unmounted or read-only mount)
    sudo zerofree -v "$ROOT_PART" || log_warn "zerofree failed, trying alternative method"
  else
    # For other filesystems, mount and use dd
    MNT="$(mktemp -d)"
    sudo mount "$ROOT_PART" "$MNT"
    ROOT_MOUNTED=1
    
    log_info "Writing zeros to free space"
    sudo dd if=/dev/zero of="$MNT/zerofile" bs=1M status=progress 2>&1 || true
    sudo rm -f "$MNT/zerofile"
    sudo sync
    
    sudo umount "$MNT"
    ROOT_MOUNTED=0
    rmdir "$MNT"
  fi

  # Cleanup function for shrink
  cleanup_shrink() {
    if [[ -n "${ROOT_MOUNTED:-}" && "$ROOT_MOUNTED" = "1" && -n "${MNT:-}" ]]; then
      sudo umount "$MNT" >/dev/null 2>&1 || true
      rmdir "$MNT" >/dev/null 2>&1 || true
    fi
    if [[ -n "${NBD_DEV:-}" ]]; then
      sudo qemu-nbd -d "$NBD_DEV" >/dev/null 2>&1 || true
    fi
  }
  trap cleanup_shrink EXIT

  # Disconnect NBD
  log_info "Disconnecting NBD device"
  sudo qemu-nbd -d "$NBD_DEV"
  sleep 1

  # Convert with compression to reclaim space
  TMP_OUT="${OUT}.tmp"
  log_info "Converting image with compression to reclaim space"
  qemu-img convert -O qcow2 -c -p "$OUT" "$TMP_OUT"
  
  # Replace original with compressed version
  mv "$TMP_OUT" "$OUT"
  
  # Get final size
  FINAL_SIZE=$(du -h "$OUT" | cut -f1)
  log_info "Shrink completed"
  log_info "Initial size: $INITIAL_SIZE"
  log_info "Final size: $FINAL_SIZE"
  log_info "Image shrunk: $OUT"
  
  trap - EXIT
}

build_boot() {
  TARGET_TEE="${TARGET_TEE:-""}"
  if [[ ! " ${SIMPLICITEE_TARGET_TEES[@]} " =~ " $TARGET_TEE " ]]; then
    die "TARGET_TEE must be one of: ${SIMPLICITEE_TARGET_TEES[*]}"
  fi
  log_info "Building boot components for target TEE: $TARGET_TEE"
  ${BASE_TEE_DIR}/${TARGET_TEE}.sh build_boot
}

clean() {
  TARGET_TEE="${TARGET_TEE:-""}"
  # if TARGET_TEE is not set clean the base image
  if [[ -z "$TARGET_TEE" ]]; then
    log_info "Cleaning up base cloud image at $OUT"
    rm -f "$OUT"
    exit 0
  fi
  # if TARGET_TEE is set clean the corresponding image
  if [[ ! " ${SIMPLICITEE_TARGET_TEES[@]} " =~ " $TARGET_TEE " ]]; then
    log_error "Available target TEEs:"
    for tee in "${SIMPLICITEE_TARGET_TEES[@]}"; do
      log_error " - $tee"
    done
    exit 1
  fi
  log_info "Clean image for target TEE: $TARGET_TEE"
  ${BASE_TEE_DIR}/${TARGET_TEE}.sh clean
}

# Main script
case "${1:-}" in
  fetch|grow|clean|bake|shrink|build_boot) ;;
  *)
    echo "Usage: $0 {fetch|grow|clean|bake|shrink|build_boot}"
    echo "  fetch - Download the cloud image"
    echo "  grow - Resize the cloud image"
    echo "  clean - Remove the cloud image"
    echo "  bake - Bake the cloud image for the target TEE specified by TARGET_TEE"
    echo "  shrink - Shrink the cloud image for the target TEE specified by TARGET_TEE"
    echo "  build_boot - Build boot components for the target TEE specified by TARGET_TEE"
    exit 1
    ;;
esac
if [[ "${1:-}" == "fetch" ]]; then
  fetch
fi
if [[ "${1:-}" == "grow" ]]; then
  grow
fi
if [[ "${1:-}" == "clean" ]]; then
  clean
fi
if [[ "${1:-}" == "bake" ]]; then
  bake
fi
if [[ "${1:-}" == "shrink" ]]; then
  shrink
fi
if [[ "${1:-}" == "build_boot" ]]; then
  build_boot
fi