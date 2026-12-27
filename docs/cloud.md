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

The provider must then create the `virsh` network that couples the VM MAC
addresses to static IPs. A sample NAT network definition (`network.xml`) that
reserves a `192.168.122.0/24` range and pins specific MAC addresses to static
IPs for each `step` is:

```xml
<network>
  <name>test</name>
  <forward mode='nat'/>
  <bridge name='virbr0' stp='on' delay='0'/>
  <mac address='52:54:00:52:6c:51'/>
  <ip address='192.168.122.1' netmask='255.255.255.0'>
    <dhcp>
      <range start='192.168.122.2' end='192.168.122.254'/>
      <host mac='52:54:00:12:34:56' ip='192.168.122.100'/>
      <host mac='52:54:00:12:34:57' ip='192.168.122.101'/>
      <host mac='52:54:00:12:34:58' ip='192.168.122.102'/>
      <host mac='52:54:00:12:34:59' ip='192.168.122.103'/>
      <host mac='52:54:00:12:34:5a' ip='192.168.122.104'/>
      <host mac='52:54:00:12:34:5b' ip='192.168.122.105'/>
      <host mac='52:54:00:12:34:5c' ip='192.168.122.106'/>
      <host mac='52:54:00:12:34:5d' ip='192.168.122.107'/>
      <host mac='52:54:00:12:34:5e' ip='192.168.122.108'/>
      <host mac='52:54:00:12:34:5f' ip='192.168.122.109'/>
    </dhcp>
  </ip>
</network>
```

Import and start it with `virsh` (use `dpkg -l libvirt-daemon-system` to
confirm libvirtd is available, and start it with `sudo systemctl start
libvirtd` if needed). The following workflow is idempotent: if a network with
the same `<name>` already exists, it is destroyed and undefined before the new
definition is imported, so it can be re-run safely:

```bash
NET_NAME="test"                          # must match <name> in the XML
XML="/path/to/network.xml"
VIRSH="${VIRSH:-virsh --connect qemu:///system}"

# Replace the network if it already exists.
if $VIRSH net-info "$NET_NAME" >/dev/null 2>&1; then
  $VIRSH net-destroy "$NET_NAME" || true
  $VIRSH net-undefine "$NET_NAME"
fi

$VIRSH net-define "$XML"
$VIRSH net-autostart "$NET_NAME"   # start automatically on boot
$VIRSH net-start "$NET_NAME"
$VIRSH net-dumpxml "$NET_NAME"
```

The `<uuid>` in a real definition is optional — libvirt assigns one on import —
and the `<host>` entries map each VM's MAC address to its assigned static IP.
