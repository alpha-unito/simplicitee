#!/bin/bash
set -euo pipefail

# Load common
source "$(dirname -- "${BASH_SOURCE[0]}")/../../common/base.sh"

OUT=${SIMPLICITEE_TDX_DIR}/${SIMPLICITEE_IMAGE_NAME}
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
  # make sure partition nodes appear
  sudo partprobe "$NBD_DEV" || true
  sudo udevadm settle || true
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

  # mount /boot if it's a separate partition in guest fstab
  BOOT_SPEC="$(awk '!/^#/ && $2=="/boot"{print $1; exit}' "$MNT/etc/fstab" 2>/dev/null || true)"
  if [[ -n "$BOOT_SPEC" && "$BOOT_SPEC" != "none" ]]; then
    BOOT_DEV="$(resolve_spec "$BOOT_SPEC")"
    if [[ -n "$BOOT_DEV" ]]; then
      log_info "Mounting /boot ($BOOT_DEV)"
      sudo mkdir -p "$MNT/boot"
      sudo mount "$BOOT_DEV" "$MNT/boot" || die "mount /boot failed"
      BOOT_MOUNTED=1
    fi
  fi

  # Mount ESP at /boot/efi. Prefer guest fstab, else fall back to detected ESP_PART.
  EFI_SPEC="$(awk '!/^#/ && $2=="/boot/efi"{print $1; exit}' "$MNT/etc/fstab" 2>/dev/null || true)"
  if [[ -n "$EFI_SPEC" && "$EFI_SPEC" != "none" ]]; then
    EFI_DEV="$(resolve_spec "$EFI_SPEC")"
  elif [[ -n "$ESP_PART" && -b "$ESP_PART" ]]; then
    EFI_DEV="$ESP_PART"
  fi
  if [[ -n "$EFI_DEV" ]]; then
    log_info "Mounting /boot/efi ($EFI_DEV)"
    sudo mkdir -p "$MNT/boot/efi"
    sudo mount "$EFI_DEV" "$MNT/boot/efi" || die "mount /boot/efi failed"
    EFI_MOUNTED=1
  fi

  # Bind mounts for chroot
  sudo mount --bind /dev  "$MNT/dev"
  sudo mount --bind /dev/pts "$MNT/dev/pts"
  sudo mount --bind /proc "$MNT/proc"
  sudo mount --bind /sys  "$MNT/sys"
  sudo mount --bind /run  "$MNT/run"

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

  # Copying aa and cdh config files in the VM
  log_info "Copying attestation config files to guest"
  sudo mkdir -p "$MNT/opt/guest-conf"
  sudo cp "$SIMPLICITEE_AA_FILE" "$MNT/opt/guest-conf/aa.toml"
  sudo cp "$SIMPLICITEE_CDH_FILE" "$MNT/opt/guest-conf/cdh.toml"

  # Chroot and bake the guest components (kernel, attestation-agent, confidential-data-hub)
  sudo chroot "$MNT" /bin/bash -eux <<'CHROOT'
# Install dependencies
export DEBIAN_FRONTEND=noninteractive
apt-get update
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

# Services
cat >/etc/systemd/system/attestation-agent.service <<'EOF'
[Unit]
Description=Confidential Containers Attestation Agent
After=network-online.target
Wants=network-online.target
[Service]
ExecStart=/usr/local/bin/attestation-agent --config-file /opt/guest-conf/aa.toml
Restart=always
[Install]
WantedBy=multi-user.target
EOF

# cat >/etc/systemd/system/confidential-data-hub.service <<'EOF'
# [Unit]
# Description=Confidential Data Hub (CDH)
# After=attestation-agent.service
# Wants=attestation-agent.service
# [Service]
# ExecStart=/usr/local/bin/confidential-data-hub -c /opt/guest-conf/cdh.toml
# Restart=always
# [Install]
# WantedBy=multi-user.target
# EOF

systemctl daemon-reload
systemctl enable attestation-agent

# Update and install kernel
git clone https://github.com/canonical/tdx.git && cd tdx
git checkout 3.3
TDX_SETUP_ATTESTATION=1 ./setup-tdx-guest.sh
CHROOT

  log_info "Baked guest into $OUT"
  log_info "Root partition : $ROOT_PART (FS: ${ROOT_FSTYPE:-unknown})"
  [[ -n "$ESP_PART" ]] && log_info "EFI partition  : $ESP_PART"
}

build_boot() {
  GIT_OVMF_URL="https://github.com/AMDESE/ovmf.git"
  AMDSE_COMMIT="fbe0805b2091393406952e84724188f8c1941837"
  GIT_SEVSNPMEASURE_URL="https://github.com/virtee/sev-snp-measure.git"
  SEVSNPMEASURE_VERSION="v0.0.12"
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
  git clone "$GIT_OVMF_URL" "$TMP_BOOT_BUILD_DIR/ovmf"
  cd "$TMP_BOOT_BUILD_DIR/ovmf"
  git checkout "$AMDSE_COMMIT"
  log_info "Building OVMF.fd"
  log_warn "The building need packages: uuid-dev python-is-python3 iasl nasm ninja-build python3-distutils libssl-dev"
  git submodule update --init --recursive
  make -C BaseTools clean
  make -C BaseTools -j"$(nproc)"
  . ./edksetup.sh --reconfig
  nice build -q --cmd-len=64436 -n $(getconf _NPROCESSORS_ONLN) ${GCCVERS:+-t $GCCVERS} -a X64 -p OvmfPkg/OvmfPkgX64.dsc
  log_info "Copying OVMF.fd to $SIMPLICITEE_SNP_DIR"
  cp "$TMP_BOOT_BUILD_DIR/ovmf/Build/OvmfX64/DEBUG_$GCCVERS/FV/OVMF.fd" "$SIMPLICITEE_SNP_DIR/OVMF.fd"

  # Build the sev-snp-measure tool
  log_info "Cloning $GIT_SEVSNPMEASURE_URL repository into $SIMPLICITEE_SNP_DIR"
  git clone --branch "$SEVSNPMEASURE_VERSION" --single-branch "$GIT_SEVSNPMEASURE_URL" "$SIMPLICITEE_SNP_DIR/sev-snp-measure"
  # cd "$TMP_BOOT_BUILD_DIR/sev-snp-measure"
  # log_info "Building sev-snp-measure tool"
  # python -m venv venv-snp-measure
  # source venv-snp-measure/bin/activate
  # pip install sev-snp-measure
  # deactivate
  # log_info "Copying sev-snp-measure tool to $SIMPLICITEE_SNP_DIR"
  # cp venv-snp-measure/bin/sev-snp-measure "$SIMPLICITEE_SNP_DIR"
  # ./sev-snp-measure.py --mode snp --ovmf ../OVMF.fd --vcpus 4 --vcpu-type EPYC-v4 > measurement.txt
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