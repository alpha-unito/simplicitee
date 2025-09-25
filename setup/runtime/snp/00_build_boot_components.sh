#!/bin/bash
set -euo pipefail

# Load common
source "$(dirname -- "${BASH_SOURCE[0]}")/../../common/base.sh"

BUILD_DIR="${BUILD_DIR:-$(pwd)/build}"
TARGET_DIR="${TARGET_DIR:-$(pwd)/target}"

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
git checkout amd-snp
log_info "Building amdese-amdsev OVMF..."
log_error "$(pwd)"
./build.sh ovmf
log_info "Copying OVMF.fd to %s" "$TARGET_DIR"
cp usr/local/share/qemu/OVMF.fd "$TARGET_DIR"
cd ..

# Clone sev-snp-measure repo
if [ ! -d "$BUILD_DIR/sev-snp-measure" ]; then
  log_info "Cloning sev-snp-measure repo..."
  git clone https://github.com/virtee/sev-snp-measure.git "$BUILD_DIR/sev-snp-measure"
fi
cd "$BUILD_DIR/sev-snp-measure"
log_info "Building sev-snp-measure tool..."
python -m venv venv-snp-measure
source venv-snp-measure/bin/activate
pip install sev-snp-measure
deactivate
log_info "Copying sev-snp-measure tool to %s" "$TARGET_DIR"
cp venv-snp-measure/bin/sev-snp-measure "$TARGET_DIR"
cd ..

# ./sev-snp-measure.py --mode snp --ovmf ../OVMF.fd --vcpus 4 --vcpu-type EPYC-v4 > measurement.txt