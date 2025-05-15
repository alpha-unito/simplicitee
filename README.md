# SimpliciTEE

# Config host (cloud)

# Create base CVM
As already done of systex-ae

# How to install
Requirements in the local machine:
- python3
- python3.10-venv
- qemu-system-x86_64
- genisoimage on Linux (mkisofs on Mac)
- rust to build attestation services (`curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh`)
- cryptsetup
- rsync

```bash
git clone 
python3 -m venv ~/.virtualenvs/stee
pip install -r requirements.txt
pip install .
```

# How to use: design phase
```bash
stee init --ssh_config_path ~/.ssh/config --host_name santis-2.maas
stee fetch-hardware --step_name 20250514083101
stee fetch-base-image --step_name 20250514083101

# configure user-data and meta-data inside image/ of the step then
stee prepare-image --step_name 20250514083101
```
At this point there is an image that can run inside a machine that support the selected hardware (for instance AMD SEV-SNP)

# How to use: runtime phase


# General advices
If you already use cloud-init use `sudo cloud-init clean` and reboot the VM.

To not run qemu as root in the csp:
```bash
sudo usermod -aG kvm $USER
sudo groupadd sev
sudo chown root:sev /dev/sev
sudo chmod 660 /dev/sev
sudo usermod -aG sev $USER
```