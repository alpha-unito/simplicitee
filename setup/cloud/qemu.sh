# Ubuntu 22.04, kernel 6.16
sudo apt install -y git ninja-build meson pkg-config python3 python3-venv \
  libglib2.0-dev libpixman-1-dev zlib1g-dev libfdt-dev libcap-ng-dev \
  libslirp-dev libzstd-dev libaio-dev libnuma-dev liburing-dev \
  libusb-1.0-0-dev libiscsi-dev libnfs-dev libcurl4-gnutls-dev \
  libssh-dev libjpeg-dev libpng-dev libsdl2-dev libgtk-3-dev \
  libspice-server-dev libepoxy-dev libgbm-dev libdrm-dev

QEMU_GIT_URL="https://github.com/AMDESE/qemu.git"
QEMU_COMMIT="afe54d06015d3c90b4b745e468ee3317c5513de8"
DEST_DIR="/usr/local"
git clone ${QEMU_GIT_URL}
cd qemu
git checkout ${QEMU_COMMIT}
./configure --target-list=x86_64-softmmu --prefix=${DEST_DIR}
make -j"$(nproc)"
sudo make install


# git clone --branch amd-snp-202402240000 --single-branch  https://github.com/confidential-containers/qemu.git
# cd qemu

# git submodule set-url UnitTestFrameworkPkg/Library/SubhookLib/subhook https://github.com/tianocore/edk2-subhook.git
# git submodule sync --recursive
# git submodule update --init --recursive

# ./configure \
#   --prefix="/usr/local" \
#   --target-list=x86_64-softmmu \
#   --enable-kvm \
#   --enable-slirp \
#   --enable-tools

# make -j"$(nproc)"
# sudo make install

sudo mkdir -p /usr/local/etc/qemu/
echo "allow virbr0" | sudo tee /usr/local/etc/qemu/bridge.conf
sudo chown root:root /usr/local/etc/qemu/bridge.conf
sudo chmod 0644 /usr/local/etc/qemu/bridge.conf
sudo chown root:root /usr/local/libexec/qemu-bridge-helper
sudo chmod 0755 /usr/local/libexec/qemu-bridge-helper
sudo setcap cap_net_admin+ep /usr/local/libexec/qemu-bridge-helper

