# Cloud requirements
It is not necessary to install SimpliciTEE on the cloud (untrusted remote) side. However the cloud provider needs to give some trivial and essential information to the user the will employ SimpliciTEE for securing workloads:
1. The cloud provider has to setup a `virsh` virtual network that can be used by the user. This network associate MAC address with IP address: [detail](#network-configuration).
1. The cloud provider has to inform of what kind of hardware is installed for TEEs (i.e. SEV-SNP or TDX).
1. The cloud provider has to guarantee `ssh` access to the user.
1. The cloud provider has to install a patched version of `QEMU` for the launch of Confidential VMs.
1. The cloud provider has to give the `QEMU` binary path to the user.

## SEV-SNP cloud configuration
### Host
- kernel >= 6.16.1 (tested on 6.17)
- OS (tested on Ubuntu 22.04.5 LTS)
- PSP firmware > 1.55 (tested on 1.55.49)
- QEMU (tested on `https://github.com/AMDESE/qemu.git` commit `afe54d06015d3c90b4b745e468ee3317c5513de8`)
- OVMF (tested on `https://github.com/AMDESE/ovmf.git` commit `fbe0805b2091393406952e84724188f8c1941837`)
### Guest
- kernel (tested on 6.14.0-33-generic)
- OS (tested on Ubuntu 25.04)


## TDX cloud configuration
### Host 
- kernel (tested on 6.8.0-1028-intel)
- OS (tested on Ubuntu 24.04.3 LTS)
- TDX module (tested on major_version 1, minor_version 5, build_date 20240129, build_num 698)
- TDVF, QEMU (tested on PPA setup_host of canonical)

### Guest
- kernel (tested on 6.14.0-33-generic) 
- OS (tested on Ubuntu 25.04)

## Network configuration
If `QEMU` is installed on `/usr/local` then in order to launch `QEMU` without `sudo` permissions and to configur the virtual bridge:
```bash
sudo usermod -aG kvm $USER
sudo mkdir -p /usr/local/etc/qemu/
echo "allow virbr0" | sudo tee /usr/local/etc/qemu/bridge.conf
sudo chown root:root /usr/local/etc/qemu/bridge.conf
sudo chmod 0644 /usr/local/etc/qemu/bridge.conf
sudo chown root:root /usr/local/libexec/qemu-bridge-helper
sudo chmod 0755 /usr/local/libexec/qemu-bridge-helper
sudo setcap cap_net_admin+ep /usr/local/libexec/qemu-bridge-helper
```

Finally to create the `virsh` network for the user, we provide the script `network.sh` that take as input a `network.xml` that define a network with coupled MAC-IP addresses.