#!/bin/bash
set -euo pipefail

# Load common
source "$(dirname -- "${BASH_SOURCE[0]}")/../../common/base.sh"

OUT=${SIMPLICITEE_TDX_DIR}/${SIMPLICITEE_IMAGE_NAME}
KERNEL_OUT=${SIMPLICITEE_TDX_DIR}/${SIMPLICITEE_DIRECT_KERNEL}
INITRD_OUT=${SIMPLICITEE_TDX_DIR}/${SIMPLICITEE_DIRECT_INITRD}
NBD_DEV="${NBD_DEV:-/dev/nbd1}"

# runtime state (initialized so `clean` is safe if `bake` exits early)
TMP_BOOT_BUILD_DIR=""
MNT=""
ROOT_MOUNTED=0
BIND_RESOLVE_MNT=0

bake() {
  need_root
  need qemu-nbd
  need fdisk
  need awk
  need blkid

  # if OUT exist, ask to the user if he wants to overwrite it
  if [[ -f "$OUT" ]]; then
    read -p "Output file $OUT already exists. Overwrite? (y/N) " -r
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
      log_info "Aborting."
      exit 0
    fi
    log_info "Removing existing output file $OUT"
    rm -f "$OUT"
  fi
  log_info "Copying default image to $OUT"
  cp -f "${SIMPLICITEE_IMAGES_DIR}/${SIMPLICITEE_IMAGE_NAME}" "$OUT"

  # clean nbd and attach the image
  sudo modprobe nbd max_part=32
  log_info "Cleaning up any connected NBD devices"
  for nbd in /dev/nbd*; do
    [ -b "$nbd" ] && sudo qemu-nbd -d "$nbd" >/dev/null 2>&1 || true
  done
  log_info "Attaching image $OUT to $NBD_DEV"
  sudo qemu-nbd -c "$NBD_DEV" "$OUT"
  sleep 2

  # derive ROOT and ESP from `fdisk -l` (pick largest Linux filesystem) -----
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
  ESP_PART="$(
    awk '$1 ~ /^\/dev\/nbd/ && $0 ~ /EFI System/ { print $1; exit }' <<<"$fd_out"
  )"
  [[ -n "$ROOT_PART" && -b "$ROOT_PART" ]] || { echo "$fd_out"; die "Could not determine root partition"; }
  [[ -n "$ESP_PART" ]] && echo "[i] EFI partition : $ESP_PART"
  log_info "Root partition: $ROOT_PART"

  ROOT_FSTYPE="$(sudo blkid -o value -s TYPE "$ROOT_PART" || true)"
  log_info "Root filesystem type: ${ROOT_FSTYPE:-unknown}"

  # Mount root (and ESP if present)
  MNT="$(mktemp -d)"
  sudo mount "$ROOT_PART" "$MNT"
  ROOT_MOUNTED=1
  if [[ -n "$ESP_PART" && -b "$ESP_PART" ]]; then
    sudo mkdir -p "$MNT/boot/efi"
    sudo mount "$ESP_PART" "$MNT/boot/efi" || true
  fi

  # Bind mounts for chroot
  sudo mount --bind /dev  "$MNT/dev"
  sudo mount --bind /proc "$MNT/proc"
  sudo mount --bind /sys  "$MNT/sys"

  # Fix resolv.conf inside chroot
  if sudo test -L "$MNT/etc/resolv.conf"; then
    sudo rm -f "$MNT/etc/resolv.conf"
  fi
  if [[ -f /etc/resolv.conf ]]; then
    sudo cp -f /etc/resolv.conf "$MNT/etc/resolv.conf"
  else
    echo -e "nameserver 1.1.1.1\noptions timeout:2 attempts:2" | sudo tee "$MNT/etc/resolv.conf" >/dev/null
  fi
  if [[ -d /run/systemd/resolve ]]; then
    sudo mkdir -p "$MNT/run/systemd/resolve"
    sudo mount --bind /run/systemd/resolve "$MNT/run/systemd/resolve"
    BIND_RESOLVE_MNT=1
  fi

  # Determine target kernel version
  TARGET_KERNEL="$(sudo chroot "$MNT" bash -c 'ls /lib/modules | sort -V | tail -1')"
  log_info "Target kernel inside chroot: $TARGET_KERNEL"

  # Copying aa, cdh and unlock script in the VM
  log_info "Copying attestation config files to guest"
  sudo mkdir -p "$MNT/opt/guest-conf"
  sudo cp "$SIMPLICITEE_AA_FILE" "$MNT/opt/guest-conf/aa.toml"
  sudo cp "$SIMPLICITEE_CDH_FILE" "$MNT/opt/guest-conf/cdh.toml"
  sudo cp "$SIMPLICITEE_UNLOCK_DISKS_SCRIPT" "$MNT/opt/guest-conf/unlock_disks.sh"

  # Chroot and bake the guest components (kernel, attestation-agent, confidential-data-hub)
  sudo chroot "$MNT" /bin/bash -eux <<'CHROOT'
# Install dependencies
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get --reinstall install -y linux-image-$(ls /lib/modules | sort -V | tail -1) \
                              linux-modules-$(ls /lib/modules | sort -V | tail -1) \
                              linux-modules-extra-$(ls /lib/modules | sort -V | tail -1)
update-initramfs -u -k $(ls /lib/modules | sort -V | tail -1)

apt-get install -y --no-install-recommends \
  ca-certificates curl git build-essential pkg-config libssl-dev cmake clang llvm \
  cryptsetup libbz2-dev zlib1g-dev musl-tools protobuf-compiler

# Install Rust
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
source /root/.cargo/env
cargo --version && rustc --version

# Build guest-components
if [ ! -d /opt/guest-components ]; then
  git clone https://github.com/confidential-containers/guest-components.git /opt/guest-components
fi
cd /opt/guest-components
make clean || true

# attestation agent
cd attestation-agent
make ATTESTER=tdx-attester && make install

# confidential-data-hub
cd /opt/guest-components/confidential-data-hub
make RESOURCE_PROVIDER=kbs && make install

# Create systemd service for unlock_disks.sh
cat > /etc/systemd/system/unlock-disks.service <<'EOF'
[Unit]
Description=Unlock encrypted disks at startup
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStartPre=/bin/sh -c 'while [ ! -f /tmp/cmdline.txt ]; do sleep 1; done'
ExecStart=/bin/bash /opt/guest-conf/unlock_disks.sh
RemainAfterExit=yes
StandardOutput=append:/run/unlock_disks.log
StandardError=append:/run/unlock_disks.log

[Install]
WantedBy=multi-user.target
EOF

# Make unlock_disks.sh executable
chmod +x /opt/guest-conf/unlock_disks.sh

# Enable the service
systemctl enable unlock-disks.service
CHROOT

  # Extract kernel and initrd from the baked guest
  log_info "Extracting kernel and initrd from guest"
  
  # Find the kernel in /boot
  KERNEL_PATH=$(sudo find "$MNT/boot" -name "vmlinuz-*" -type f | sort -V | tail -1)
  if [[ -z "$KERNEL_PATH" ]]; then
    log_warn "Could not find kernel in $MNT/boot"
  else
    log_info "Found kernel: $KERNEL_PATH"
    sudo cp "$KERNEL_PATH" "$KERNEL_OUT"
    sudo chmod 644 "$KERNEL_OUT"
    log_info "Kernel extracted to $KERNEL_OUT"
  fi
  
  # Find the initrd in /boot
  INITRD_PATH=$(sudo find "$MNT/boot" -name "initrd.img-${TARGET_KERNEL}" -o -name "initramfs-${TARGET_KERNEL}.img" -type f | sort -V | tail -1)
  if [[ -z "$INITRD_PATH" ]]; then
    # Fallback: try any initrd file
    INITRD_PATH=$(sudo find "$MNT/boot" -name "initrd.img-*" -o -name "initramfs-*.img" -type f | sort -V | tail -1)
  fi
  if [[ -z "$INITRD_PATH" ]]; then
    log_warn "Could not find initrd in $MNT/boot"
  else
    log_info "Found initrd: $INITRD_PATH"
    sudo cp "$INITRD_PATH" "$INITRD_OUT"
    sudo chmod 644 "$INITRD_OUT"
    log_info "Initrd extracted to $INITRD_OUT"
  fi

  log_info "Baked guest into $OUT"
  log_info "Root partition : $ROOT_PART (FS: ${ROOT_FSTYPE:-unknown})"
  [[ -n "$ESP_PART" ]] && log_info "EFI partition  : $ESP_PART"
}

build_boot() {
  GIT_OVMF_URL="https://github.com/tianocore/edk2.git"
  EDK2_VERSION="edk2-stable202508"
  GIT_TDX_MEASURE_URL="https://github.com/virtee/tdx-measure.git"
  TDX_MEASURE_VERSION="v0.0.9"
  TMP_BOOT_BUILD_DIR="$(mktemp -d)"

  GCC_VERSION=$(gcc -v 2>&1 | tail -1 | awk '{print $3}')
  GCC_MAJOR=$(echo $GCC_VERSION | awk -F . '{print $1}')
  GCC_MINOR=$(echo $GCC_VERSION | awk -F . '{print $2}')
  if [ "$GCC_MAJOR" == "4" ]; then
      GCCVERS="GCC${GCC_MAJOR}${GCC_MINOR}"
  else
      GCCVERS="GCC5"
  fi

  # Build the OVMF.fd using AMDSESEV repository
  log_info "Cloning $GIT_OVMF_URL repository into $TMP_BOOT_BUILD_DIR"
  git clone --branch "$EDK2_VERSION" --single-branch "$GIT_OVMF_URL" "$TMP_BOOT_BUILD_DIR/edk2"
  cd "$TMP_BOOT_BUILD_DIR/edk2"
  
  log_info "Building edk2 OVMF.fd (OvmfPkg/IntelTdx/IntelTdxX64.dsc)"
  log_warn "The building need packages: uuid-dev python-is-python3 iasl nasm ninja-build python3-distutils libssl-dev"
  git submodule update --init --recursive
  make -C BaseTools clean
  make -C BaseTools -j"$(nproc)"
  # edksetup.sh expects some vars to be unset; disable nounset while sourcing it
  had_nounset=0
  if [[ -o nounset ]]; then had_nounset=1; set +u; fi
  export PYTHON_COMMAND=${PYTHON_COMMAND:-python3}
  . ./edksetup.sh --reconfig
  if (( had_nounset )); then set -u; fi
  nice build -q --cmd-len=64436 -n $(getconf _NPROCESSORS_ONLN) -a X64 -t $GCCVERS -p OvmfPkg/IntelTdx/IntelTdxX64.dsc -b RELEASE

  log_info "Copying OVMF.fd to $SIMPLICITEE_TDX_DIR"
  cp "$TMP_BOOT_BUILD_DIR/edk2/Build/IntelTdx/RELEASE_$GCCVERS/FV/OVMF.fd" "$SIMPLICITEE_TDX_DIR/OVMF.fd"

  # Build the tdx-measure tool
  log_info "Cloning $GIT_TDX_MEASURE_URL repository into $SIMPLICITEE_TDX_DIR"
  git clone --branch "$TDX_MEASURE_VERSION" --single-branch "$GIT_TDX_MEASURE_URL" "$SIMPLICITEE_TDX_DIR/tdx-measure"
  log_info "Patching tdx-measure to set initrd parameter correctly"
  sed -i 's/let cmdline = kernel_cmdline.to_string() + " initrd=initrd";/let cmdline = "initrd=initrd ".to_string() + kernel_cmdline;/' "$SIMPLICITEE_TDX_DIR/tdx-measure/src/kernel.rs"
  log_info "Building tdx-measure tool"
  cargo install --path "$SIMPLICITEE_TDX_DIR/tdx-measure/cli"
  # Mok files for RTMR0
  log_info "Creating empty MOK files for RTMR0 measurement"
  mkdir -p "$SIMPLICITEE_TDX_DIR/tdx-measure/mok"
  touch "$SIMPLICITEE_TDX_DIR/tdx-measure/mok/acpi_tables.bin"
  touch "$SIMPLICITEE_TDX_DIR/tdx-measure/mok/rsdp.bin"
  touch "$SIMPLICITEE_TDX_DIR/tdx-measure/mok/table_loader.bin"
  touch "$SIMPLICITEE_TDX_DIR/tdx-measure/mok/BootOrder.bin"
}

clean() {
  # Remove previous built components
  log_info "Cleaning up previous built components in $SIMPLICITEE_TDX_DIR"
  sudo rm -rf "$SIMPLICITEE_TDX_DIR"/* >/dev/null 2>&1 || true
}

cleanup() {
  need_root

  # Unmount everything under $MNT in reverse dependency order
  if [[ -n "${MNT:-}" ]]; then
    # Special bind mounts (most nested first)
    [[ -n "${BIND_RESOLVE_MNT:-}" ]] && mountpoint -q "$MNT/run/systemd/resolve" && sudo umount -l "$MNT/run/systemd/resolve" || true
    mountpoint -q "$MNT/run"      && sudo umount -l "$MNT/run"      || true
    mountpoint -q "$MNT/dev/pts"  && sudo umount -l "$MNT/dev/pts"  || true
    mountpoint -q "$MNT/dev"      && sudo umount -l "$MNT/dev"      || true
    mountpoint -q "$MNT/proc"     && sudo umount -l "$MNT/proc"     || true
    mountpoint -q "$MNT/sys"      && sudo umount -l "$MNT/sys"      || true

    # Guest’s own mountpoints (if present)
    mountpoint -q "$MNT/boot/efi" && sudo umount -l "$MNT/boot/efi" || true
    mountpoint -q "$MNT/boot"     && sudo umount -l "$MNT/boot"     || true

    # Finally unmount the root of the guest
    mountpoint -q "$MNT"          && sudo umount -l "$MNT"          || true

    rmdir "$MNT" >/dev/null 2>&1 || true
  fi

  # Disconnect nbd
  if [[ -n "${NBD_DEV:-}" ]]; then
    sudo qemu-nbd -d "$NBD_DEV" >/dev/null 2>&1 || true
    sudo udevadm settle >/dev/null 2>&1 || true
  fi

  # Remove temporary build directory
  [[ -n "${TMP_BOOT_BUILD_DIR:-}" ]] && sudo rm -rf "$TMP_BOOT_BUILD_DIR" >/dev/null 2>&1 || true
}
trap cleanup EXIT

# helper to resolve fstab spec -> block device inside the host
resolve_spec() {
  local spec="$1" dev=""
  case "$spec" in
    UUID=*)       dev="$(blkid -o device -t "${spec}")" ;;
    PARTUUID=*)   dev="$(blkid -o device -t "${spec}")" ;;
    LABEL=*)      dev="$(blkid -L "${spec#LABEL=}")" ;;
    /dev/*)       dev="$spec" ;;
    *)
      # try by PARTLABEL (rare) or give up
      [[ "$spec" == PARTLABEL=* ]] && dev="$(blkid -o device -t "${spec}")"
      ;;
  esac
  [[ -b "$dev" ]] && echo "$dev"
}

# Main script
case "${1:-}" in
  bake|build_boot|clean) ;;
  *)
    echo "Usage: $0 {bake|build_boot|clean}"
    echo "  bake - Create the cloud image with guest components"
    echo "  build_boot - Build boot components for the cloud image"
    echo "  clean - Remove the cloud image"
    exit 1
    ;;
esac
if [[ "${1:-}" == "bake" ]]; then
  bake
fi
if [[ "${1:-}" == "build_boot" ]]; then
  build_boot
fi
if [[ "${1:-}" == "clean" ]]; then
  clean
fi