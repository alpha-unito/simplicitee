# Installazione kernel 6.17
sudo apt install -y \
    build-essential gcc g++ libncurses-dev bison flex bc perl python3 zlib1g-dev libssl-dev \
    libelf-dev libudev-dev libpci-dev xz-utils fakeroot git cpio pkg-config python3-dev \
    libdw-dev systemtap-sdt-dev libunwind-dev libslang2-dev libperl-dev python3-setuptools \
    libcap-dev libnuma-dev libbabeltrace-ctf-dev libcapstone-dev libpfm4-dev libtraceevent-dev \
    openjdk-21-jdk

wget https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-6.17.tar.gz
tar -xvf linux-6.17.tar.gz
rm *.gz

cd linux-6.17/
cp -v /boot/config-$(uname -r) .config
./scripts/config --disable SYSTEM_TRUSTED_KEYS
./scripts/config --disable SYSTEM_REVOCATION_KEYS
make -j32
make modules -j32
sudo make modules_install
sudo make install

sudo shutdown now

sudo chown root:sev /dev/sev
sudo chmod 660 /dev/sev