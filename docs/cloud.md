# Cloud/provider requirements

SimpliciTEE does not need to be installed on the untrusted remote side. The
cloud provider must supply:

1. A `virsh` virtual network that associates MAC addresses with IP addresses.
2. The available TEE hardware type, such as SEV-SNP or TDX.
3. SSH access for the user.
4. A QEMU build patched for confidential VMs.
5. The path to that QEMU binary.

## SEV-SNP

The following versions are the tested configuration:

### Host

- Kernel >= 6.16.1 (tested on 6.17)
- Ubuntu 22.04.5 LTS
- PSP firmware > 1.55 (tested on 1.55.49)
- QEMU from `AMDESE/qemu`, commit
  `afe54d06015d3c90b4b745e468ee3317c5513de8`
- OVMF from `AMDESE/ovmf`, commit
  `fbe0805b2091393406952e84724188f8c1941837`

### Guest

- Kernel 6.14.0-33-generic
- Ubuntu 25.04

## Intel TDX

The following versions are the tested configuration:

### Host

- Kernel 6.8.0-1028-intel
- Ubuntu 24.04.3 LTS
- TDX module major version 1, minor version 5, build date 20240129, build
  number 698
- TDVF and QEMU from Canonical's PPA `setup_host`

### Guest

- Kernel 6.14.0-33-generic
- Ubuntu 25.04

## Network configuration

If QEMU is installed under `/usr/local`, configure the bridge helper so QEMU
can launch without `sudo`:

```bash
sudo usermod -aG kvm "$USER"
sudo mkdir -p /usr/local/etc/qemu/
echo "allow virbr0" | sudo tee /usr/local/etc/qemu/bridge.conf
sudo chown root:root /usr/local/etc/qemu/bridge.conf
sudo chmod 0644 /usr/local/etc/qemu/bridge.conf
sudo chown root:root /usr/local/libexec/qemu-bridge-helper
sudo chmod 0755 /usr/local/libexec/qemu-bridge-helper
sudo setcap cap_net_admin+ep /usr/local/libexec/qemu-bridge-helper
```

The provider must then create the `virsh` network. The repository includes
`setup/cloud/network.sh`, which accepts a `network.xml` defining the coupled
MAC/IP addresses.
