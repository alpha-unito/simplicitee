#!/bin/bash
set -euo pipefail

# Load common
source "$(dirname -- "${BASH_SOURCE[0]}")/../../common/base.sh"

OUT=${SIMPLICITEE_SNP_DIR}/${SIMPLICITEE_IMAGE_NAME}
NBD_DEV="${NBD_DEV:-/dev/nbd1}"
# Template configuration files for attestation-agent and confidential-data-hub
AA_CONFIG="${AA_CONFIG:-${SIMPLICITEE_ATTESTATION_DIR}/aa_template.toml}"
CDH_CONFIG="${CDH_CONFIG:-${SIMPLICITEE_ATTESTATION_DIR}/cdh_template.toml}"

# The following are used to substitute variables in the config files
AS_IP="${AS_IP:-130.192.212.209}"
AS_PORT="${AS_PORT:-50004}"
KBS_IP="${KBS_IP:-130.192.212.209}"
KBS_PORT="${KBS_PORT:-8080}"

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
  log_info "Copying nocc image to $OUT"
  cp -f "${SIMPLICITEE_NOCC_DIR}/${SIMPLICITEE_IMAGE_NAME}" "$OUT"

  # clean nbd and attach the image
  sudo modprobe nbd max_part=32
  log_info "Cleaning up any connected NBD devices"
  for nbd in /dev/nbd*; do
    [ -b "$nbd" ] && sudo qemu-nbd -d "$nbd" >/dev/null 2>&1 || true
  done
  log_info "Attaching image $OUT to $NBD_DEV"
  sudo qemu-nbd -c "$NBD_DEV" "$OUT"
  sleep 2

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

  sudo mkdir -p "$MNT/opt/guest-conf"
  # substitute variables in config files
  sed -e "s|AS_IP|$AS_IP|g" -e "s|AS_PORT|$AS_PORT|g" \
      -e "s|KBS_IP|$KBS_IP|g" -e "s|KBS_PORT|$KBS_PORT|g" \
      "$AA_CONFIG" | sudo tee "$MNT/opt/guest-conf/aa.toml" >/dev/null
  sed -e "s|KBS_IP|$KBS_IP|g" -e "s|KBS_PORT|$KBS_PORT|g" \
      "$CDH_CONFIG" | sudo tee "$MNT/opt/guest-conf/cdh.toml" >/dev/null

  # Chroot and bake the guest components (kernel, attestation-agent, confidential-data-hub)
  sudo chroot "$MNT" /bin/bash -eux <<'CHROOT'
# Update and install kernel
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get --reinstall install -y linux-image-$(ls /lib/modules | sort -V | tail -1) \
                              linux-modules-$(ls /lib/modules | sort -V | tail -1) \
                              linux-modules-extra-$(ls /lib/modules | sort -V | tail -1)
update-initramfs -u -k $(ls /lib/modules | sort -V | tail -1)

# Enable sev-guest module
echo sev-guest > /etc/modules-load.d/sev-guest.conf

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
make ATTESTER=snp-attester && make install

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
CHROOT

  log_info "Baked guest into $OUT"
  log_info "Root partition : $ROOT_PART (FS: ${ROOT_FSTYPE:-unknown})"
  [[ -n "$ESP_PART" ]] && log_info "EFI partition  : $ESP_PART"
}

build_boot() {
  AMDSE_COMMIT="198778346f44002eb5627eab8d0deef72ed12ad2"
  SEVSNPMEASURE_VERSION="v0.0.12"
  TMP_BOOT_BUILD_DIR="$(mktemp -d)"

  # Build the OVMF.fd using amdese-amdsev
  log_info "Cloning amdese-amdsev repository into %s" "$TMP_BOOT_BUILD_DIR"
  git clone https://github.com/confidential-containers/amdese-amdsev.git "$TMP_BOOT_BUILD_DIR/amdese-amdsev"
  cd "$TMP_BOOT_BUILD_DIR/amdese-amdsev"
  git checkout "$AMDSE_COMMIT"
  log_info "Building amdese-amdsev OVMF.fd"
  log_warn "The building need packages: uuid-dev python-is-python3 iasl nasm ninja-build python3-distutils libssl-dev"
  ./build.sh ovmf
  log_info "Copying OVMF.fd to %s" "$SIMPLICITEE_SNP_DIR"
  cp usr/local/share/qemu/OVMF.fd "$SIMPLICITEE_SNP_DIR/OVMF.fd"

  # Build the sev-snp-measure tool
  log_info "Cloning sev-snp-measure repository into %s" "$TMP_BOOT_BUILD_DIR"
  git clone --branch "$SEVSNPMEASURE_VERSION" --single-branch https://github.com/virtee/sev-snp-measure.git "$TMP_BOOT_BUILD_DIR/sev-snp-measure"
  cd "$TMP_BOOT_BUILD_DIR/sev-snp-measure"
  log_info "Building sev-snp-measure tool"
  python -m venv venv-snp-measure
  source venv-snp-measure/bin/activate
  pip install sev-snp-measure
  deactivate
  log_info "Copying sev-snp-measure tool to %s" "$SIMPLICITEE_SNP_DIR"
  cp venv-snp-measure/bin/sev-snp-measure "$SIMPLICITEE_SNP_DIR"
  # ./sev-snp-measure.py --mode snp --ovmf ../OVMF.fd --vcpus 4 --vcpu-type EPYC-v4 > measurement.txt
}

clean() {
  need_root
  # Unmount bind mounts and root
  if [[ -n "${BIND_RESOLVE_MNT:-}" && -n "${MNT:-}" ]]; then
    sudo umount "$MNT/run/systemd/resolve" >/dev/null 2>&1 || true
  fi
  # Unmount root
  if [[ -n "${ROOT_MOUNTED:-}" && "$ROOT_MOUNTED" = "1" ]]; then
    sudo umount -l "$MNT/dev" "$MNT/proc" "$MNT/sys" >/dev/null 2>&1 || true
    sudo umount -l "$MNT/boot/efi" >/dev/null 2>&1 || true
    sudo umount -l "$MNT" >/dev/null 2>&1 || true
  fi
  # Remove bind mounts and root mount dir
  if [[ -n "${MNT:-}" ]]; then
    rmdir "$MNT" >/dev/null 2>&1 || true
  fi
  # Disconnect nbd
  if [[ -n "${NBD_DEV:-}" ]]; then
    sudo qemu-nbd -d "$NBD_DEV" >/dev/null 2>&1 || true
  fi
  # Remove temporary build directory
  if [[ -n "${TMP_BOOT_BUILD_DIR:-}" ]]; then
    sudo rm -rf "$TMP_BOOT_BUILD_DIR" >/dev/null 2>&1 || true
  fi
  # Remove previous built components
  sudo rm -rf "$SIMPLICITEE_SNP_DIR"/* >/dev/null 2>&1 || true
}
trap clean EXIT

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