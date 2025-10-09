# SimpliciTEE
SimpliciTEE is an intermediary tool between the user and a cloud provider. Its aim is to hide to the user the complexity of the confidential computing techinque that are used to protect sensitive computation. It is designed to work with Workflow Management Systems (WMSs) in order to get the end-to-end confidentiality in complex scientific worklfow.

In this repository is presented a Proof-Of-Concept of SimpliciTEE. This POC is able to works with confidential AMD SEV-SNP virtual machine. In the future, we plan to extend and generalized for other confidential architecture like Intel TDX VM and process-based Intel SGX.

## Tested configuration
Linux

## Cloud configuration requirements

In order to run a confidential application, it is necessary that the remote location (i.e., the Cloud Service Provider) provides the confidential setup. The CSP must install confidential hardware (e.g., AMD SEV-SNP CPUs).

Furthermore for each enabled `USER`, the CSP has to provide a `/etc/stee/USER/available_configuration.toml` configuration file that specify the available option like that:
```toml
[hardware]
type = ["amd-sev-snp"]

[vm]
cpu_family = "Genoa"
vcpu_count = [16, 2, 4, 8, 32]
guest_policy = 0x30000
kernel_cmdline = "console=ttyS0 earlyprintk=serial root=/dev/sda boot=encrypted"

[launch]
hypervisor = "qemu-system-x86_64"
memory = [16384, 4096, 8192, 32768]

[launch.network]
type = "bridge"
```

SimpliciTEE will help the user during the design phase to setup the VM options in an easy interactive way, or taking defualt values.

## Local requirements

SimpliciTEE will run locally in respect to the user. So the user machine needs a list of tool to prepare, build and manage the confidential VM:
- python3
- python3.10-venv
- qemu-system-x86_64
- genisoimage
- rust to build attestation services (`curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh`)
- cryptsetup
- rsync
- nbd

After the installation of the required tools, it is possible to build SimpliciTEE by starting from the current GitHub repository:
```bash
cd simplicitee/utils/attestation
cargo build
cd ../../../
python3 -m venv ~/.virtualenvs/stee
source ~/.virtualenvs/stee/bin/activate
pip install -r requirements.txt
pip install .
pip install .[streamflow]
```

## How to use: build phase
In this phase the user builds the necessary components to run a confidential workflow. That means:
- Building and installing the componenets of trustee in order to perform the attestation;
- Fetching the VM that is able to run in confidential mode (e.g. Ubuntu 25.04 for AMD SEV-SNP)

### Building attestation/measuring components
```bash
cd att_components
./att_components_setup.sh
```

### Fetching VM
```bash
cd runtime/no-cc # or snp
./fetch_image.sh
```

## How to use: design phase
In this phase the user prepares the VM to be executed in a confidential setting.

The first command initializes the local folder (in `~/.stee`) for the step. The identification name is the timestamp of the execution of the following command. It is possible also to append a suffix name with `--suffix_step_name` option. This command creates a `conf.toml` file that will contain all the informations to execute the application in a remote environment. SSH is used to access the remote machine, and an arbitrary SSH config file is given with `--ssh_config_path`. The `--host_name` option specifies which is the host to connect in the SSH config file, and the `--home_folder` indicates which is the folder where operate in the remote machine.
```bash
stee init                             \
  --ssh_config_path ~/.ssh/config     \
  --host_name santis-2.maas           \
  --home_folder /home/ubuntu/csp_home \
  --hardware_type nocc | tdx | snp
```

Once the `conf.toml` is inizialized in the right folder, it is necessary to fetch the configuration availbale in the remote machine. For this aim, the remote CSP provides a `/etc/stee/USER/available_configuration.toml`. The user has two option, the former is to give just the `--step_name` option and select iteratively all the options. The latter is to use the `--default` flag that select automatically the first option given by the CSP.
```bash
stee fetch-available-configuration --step_name 20250521084621
# or use
stee fetch-available-configuration --step_name 20250521084621 --default
```

At this point the user can fetch a prebuilt base image, that is able to run as confidential, from a remote curated catalog. During this phase are fetched also a curated OVMF and iniramfs that will be used to make the attestation during the boot. All these files will be placed inside `~/.stee/STEP_ID/image` folder.
```bash
stee fetch-base-image --step_name 20250521084621
```

**Note:** the four commands above can be replaced with:
```bash
stee design-vm  --ssh_config_path ~/.ssh/config --host_name santis-2.maas --home_folder /home/ubuntu/csp_home
```

Now you have to configure the base image for the workload that you want to run. To do that you can launch `qemu` locally and prepare the image manually.
```bash
qemu-system-x86_64 -m 16384 -smp 16 -hda base_image.qcow2 -net nic -net user -nographic
```

Otherwise you can automatically configure the VM using `cloud-init`. You have to define `user-data` and `meta-data` inside `image/` of the step. Finally you have to run and wait the end of the execution of this command:
```bash
stee prepare-image --step_name 20250521084621 --ncpu 16 --memory 16384
```

At this point there is an image that can run inside a machine that support the selected hardware (for instance AMD SEV-SNP). To guarentee an end-to-end protection, it is also necessary protect data at-rest. We provide a simple command that encrypt with LUKS full-disk encryption by using a user chosen password. This will create `encrypted.qcow2` inside the `image` folder of the step.
```bash
stee encrypt-vm --step_name 20250521084621 --luks_password 1234
```

Finally you can move th VM to the remote location with:
```bash
stee move-vm --step_name 20250521084621
# or move the non-confidential image (base_image.qcow2)
stee move-vm --step_name 20250521084621 --non_confidential
```

## How to use: runtime phase

To start, attest and unlock the VM on the remote machine

```bash
stee start --luks-password 1234 20250521084621
```

or deploy the non-confidential VM

```bash
stee test start 20250521084621
```

To shutdown the VM

```bash
stee stop 20250521084621
```

To execute an arbitrary command in the VM

```bash
stee exec 20250521084621 -- "ls -la"
```

## General secondary advices

If you already use cloud-init use `sudo cloud-init clean` and reboot the VM.

To not run QEMU as root in the cloud provider machine:
```bash
sudo usermod -aG kvm $USER
sudo groupadd sev
sudo chown root:sev /dev/sev
sudo chmod 660 /dev/sev
sudo usermod -aG sev $USER
sudo chown root:root qemu-bridge-helper
sudo chmod u+s qemu-bridge-helper
```