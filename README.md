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
- nbd

```bash
git clone 
python3 -m venv ~/.virtualenvs/stee
pip install -r requirements.txt
pip install .
```

# How to use: design phase
You can run commands one by one as follows:
```bash
stee init --ssh_config_path ~/.ssh/config --host_name santis-2.maas --home_folder /home/ubuntu/csp_home

stee fetch-available-configuration --step_name 20250516074552
# or use
stee fetch-available-configuration --step_name 20250516074552 --default

stee fetch-base-image --step_name 20250516074552
```

The four commands above can be replaced with:
```bash
stee design-vm  --ssh_config_path ~/.ssh/config --host_name santis-2.maas --home_folder /home/ubuntu/csp_home
```

Now you have to configure the base image for the workload that you want to run. To do that you can launch qemu locally and prepare the image manually.
```bash
qemu-system-x86_64 \
    -m 4096 \
    -smp 4 \
    -hda base_image.qcow2 \
    -net nic \
    -net user
```

Otherwise you can automatically configure the VM using cloud-init. You have to define user-data and meta-data inside image/ of the step. Finally tou have to run:
```bash
stee prepare-image --step_name 20250516074552 --ncpu 4 --memory 4096
```
At this point there is an image that can run inside a machine that support the selected hardware (for instance AMD SEV-SNP)

To guarentee an end-to-end protection, it is also necessary protect data at-rest. We provide a simple command that encrypt with LUKS full-disk encryption by using a user chosen password.
```bash
stee encrypt-vm --step_name 20250516074552 --luks_password 123456
```

Finally you can move th VM to the remote location
```bash
stee move-vm --step_name 20250516074552
```

# How to use: runtime phase
To start, attest and unlock the VM on the remote machine
```bash
stee deploy-vm --step_name 20250516074552 --luks_password 123456
```

# General advices
If you already use cloud-init use `sudo cloud-init clean` and reboot the VM.

To not run qemu as root in the csp:
```bash
sudo usermod -aG kvm $USER
sudo groupadd sev
sudo chown root:sev /dev/sev
sudo chmod 660 /dev/sev
sudo usermod -aG sev $USER
sudo chown root:root /home/ubuntu/snp-guard-in-memory-storage/build/snp-release/usr/local/libexec/qemu-bridge-helper
sudo chmod u+s /home/ubuntu/snp-guard-in-memory-storage/build/snp-release/usr/local/libexec/qemu-bridge-helper
```