#!/bin/bash
set -euo pipefail

# Load common
source "$(dirname -- "${BASH_SOURCE[0]}")/../../common/base.sh"

BUILD_DIR="${BUILD_DIR:-$(pwd)/build}"
TARGET_DIR="${TARGET_DIR:-$(pwd)/target}"
AMDSE_COMMIT="198778346f44002eb5627eab8d0deef72ed12ad2"
SEVSNPMEASURE_VERSION="v0.0.12"

# Cleaning function
cleanup() {
  log_info "Removing build dir %s" "$BUILD_DIR"
  sudo rm -rf "$BUILD_DIR"
  log_info "Removing target dir %s" "$TARGET_DIR"
  sudo rm -rf "$TARGET_DIR"
  exit 0
}

# If $1 is "clean", run cleanup and exit
if [[ "${1:-}" == "clean" ]]; then
  cleanup
fi

mkdir -p "$BUILD_DIR"
mkdir -p "$TARGET_DIR"

# Clone amdese-amdsev repo
if [ ! -d "$BUILD_DIR/amdese-amdsev" ]; then
  log_info "Cloning amdese-amdsev repo..."
  git clone https://github.com/confidential-containers/amdese-amdsev.git "$BUILD_DIR/amdese-amdsev"
fi
cd "$BUILD_DIR/amdese-amdsev"
git checkout "$AMDSE_COMMIT"
log_info "Building amdese-amdsev OVMF.fd"
sudo apt-get install -y uuid-dev python-is-python3 iasl nasm ninja-build python3-distutils libssl-dev
./build.sh ovmf
log_info "Copying OVMF.fd to %s" "$TARGET_DIR"
cp usr/local/share/qemu/OVMF.fd "$TARGET_DIR"

# Clone sev-snp-measure repo
if [ ! -d "$BUILD_DIR/sev-snp-measure" ]; then
  log_info "Cloning sev-snp-measure repo..."
  git clone --branch "$SEVSNPMEASURE_VERSION" --single-branch https://github.com/virtee/sev-snp-measure.git "$BUILD_DIR/sev-snp-measure"
fi
cd "$BUILD_DIR/sev-snp-measure"
log_info "Building sev-snp-measure tool..."
python -m venv venv-snp-measure
source venv-snp-measure/bin/activate
pip install sev-snp-measure
deactivate
log_info "Copying sev-snp-measure tool to %s" "$TARGET_DIR"
cp venv-snp-measure/bin/sev-snp-measure "$TARGET_DIR"

# Move the components to the system target dir
log_info "Moving built components to %s" "$SYSTEM_TARGET_DIR"
sudo mkdir -p "$SYSTEM_TARGET_DIR/runtime/snp/"
sudo mv "$TARGET_DIR/OVMF.fd" "$SYSTEM_TARGET_DIR/runtime/snp/"
sudo mv "$TARGET_DIR/sev-snp-measure" "$SYSTEM_TARGET_DIR/runtime/snp/"
# ./sev-snp-measure.py --mode snp --ovmf ../OVMF.fd --vcpus 4 --vcpu-type EPYC-v4 > measurement.txt