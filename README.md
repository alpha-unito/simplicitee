# SimpliciTEE
SimpliciTEE is an intermediary tool between the user and an external provider (i.e. the Cloud Service Provider). Its aim is to hide to the user the complexity of the confidential computing techniques that are used to protect sensitive computation. It is designed to work with the StreamFlow Workflow Management System (WMS) in order to get the end-to-end protection for complex scientific workflow.

The SimpliciTEE lifecycle is split in three phases:
1. [Setup](#setup-phase). Required once to install attestation components and setup static VM images.
1. [Design](#design-phase). Required for each application/step that it is necessary to deploy remotely.
1. [Runtime](#runtime-phase). It serves to manage running CVMs in untrusted infrastructures.

## Cloud configuration requirements
In order to run a confidential workload, it is necessary that the remote location (CSP) provides some trivial info to the user that will use SimpliciTEE. This info are detailed [here](/setup/cloud/README.md).

## Local requirements
SimpliciTEE will run locally in respect to the user. So the user machine needs a list of tool to prepare, build and manage the confidential VMs:
- python3
- docker
- docker compose
- qemu-system-x86_64
- genisoimage
- cryptsetup
- rsync
- nbd
- openssl
- cargo

*Note*: The `encrypt-image` and `prepare-data` commands operate on block devices, LUKS volumes and mount points, so they must be run with root privileges (e.g. `sudo stee ...`).


## Install
After the installation of the required tools, it is possible to build SimpliciTEE by starting from the current GitHub repository:
```bash
python3 -m venv ~/.virtualenvs/simplicitee
source ~/.virtualenvs/simplicitee/bin/activate
pip install .
pip install .[streamflow]
```

## Setup phase
In this phase the user builds the necessary components to run a confidential workflow. That means:
- Building and installing the attestation components.
- Fetching a base Ubuntu VM. 
- Enable the VM to run in confidential mode using TEEs.

From top level directory, you need move in the setup directory and create the SimpliciTEE configuration folder structure:
 ```bash
cd setup
make init
```

For the setup of the attesation infrastructure:
```bash
make att_build
```

For fetching the Ubuntu image
```bash
make image_fetch 
```

Then you can grow the image to a specific `SIZE_GB` with:
```bash
make image_grow
```

Finally you can bake locally an image that support a TEE, the measurement tool and the virtual firmware needed to run the CVM:
```bash
TARGET_TEE=CHOICE make image_bake
TARGET_TEE=CHOICE make image_build_boot
```
Where target TEE can be:
- `nocc` for no confidential computing (standard image just for testing purpose).
- `snp` for SEV-SNP CVMs.
- `TDX` for TDX CVMs.

## Design phase
In this phase the user prepares the VM to be executed in a confidential setting.

### `init` command
The first command initializes the local folder (in `~/.simplicitee`) for the step. This command creates a `conf.toml` file that will contain all the information to execute the application in a remote environment. `SSH` is used to access the remote machine, and an arbitrary `SSH` config file is given with `--ssh_config_path`. The `--host_name` option specifies which is the host to connect in the `SSH` config file, and the `--home_folder` indicates which is the folder where operate in the remote machine.
```bash
stee init \
--step_name test_SNP \
--ssh_config_path ~/.ssh/config \
--host_name santis-2.maas \
--hypervisor /usr/local/bin/qemu-system-x86_64 \
--home_folder /home/ubuntu/csp_home \
--hardware_type snp
```
Parameters:
- `step_name` is the unique name for VM that you are building.
- `ssh_config_path` is the path to the config file for SSH. It must contain a resolution for `host_name`. Proxy jumps are handled transparently by SimpliciTEE.
- `host_name` is the name inside the config
- `home_folder` is the folder in which SimpliciTEE will operate inside the remote machine
- `hypervisor` is the path to the remote hypervisor
- `hardware_type` is the type of hardware features that the step will use. Currently supported:
  - `nocc` for no confidential computing. Data in use are not protected
  - `snp` for SEV-SNP VM
  - `tdx` for Trust Domain VM
- Some extra arguments can be provided for the step. For instance `--cpu_family EPYC-v4` for `snp` hardware type.

### `prepare-image` command
During the `init` command is built also a default `user-data`/`meta-data` pair. These files are located inside `~/.simplicitee/steps/STEP_NAME/` and the `user-data` contains some placeholder that will be filled during the execution of `prepare-image`.

The `prepare-image` command will launch locally the VM with `qemu-system-x86_64` for cloud-init the VM. The user is free to update this files as prefers:
```bash
stee prepare-image --step_name test_SNP \
--ncpu 4 \
--memory 4096 \
--hostname test_SNP \
--username ubuntu \
--ssh_key ~/.ssh/id_ed25519.pub \
--ssh_key ~/.ssh/id_rsa.pub \
--password 1234
```
Parameters:
- `ncpu` is the number of vcpu allocated to the local launched VM for doing the `cloud-init`.
- `memory` is the number of MB allocated to the local launched VM for doing the `cloud-init`.
- `hostname` is the the name for the VM
- `username` is the default user where SimpliciTEE operates
- `ssh-key` is the local key used for the future connection upon the VM will be in the remote host (you can specify more than one)
- If `password` is set then the user can log also with it (it must be used just in testing configurations).

*Note*:If you already use cloud-init use `sudo cloud-init clean` and reboot the VM.

### `encrypt-image` command
At this point there is an image that can run inside a machine that support the selected hardware (for instance AMD SEV-SNP). To guarantee an end-to-end protection, it is also necessary protect data at-rest. For do this you can encrypt the full disk of the VM with LUKS ana a randomly generated password:
```bash
sudo stee encrypt-image --step_name test_SNP \
--integrity
```
Parameters:
- `integrity` is a flag that enable also the integrity protection (`--integrity hmac-sha256` LUKS). Be careful if you want to use the integrity because it will take all the space of the virtual size of the disk. If you have an image with virtual disk size of 200G, it will take 200G during the creation of the integrity protected image.

*Note*: This command requires root privileges. Run it with `sudo`, e.g. `sudo stee encrypt-image --step_name test_SNP`.

### `prepare-data` command
It is possible also to create an arbitrary number of disk for data. These disks will be handled transparently by SimpliciTEE. The user must provide a TOML file like this:
```toml
[[disks]]
name = "disk1"
remote_mount = "/mnt/disk1"
files = [
  "local_path_to_file",
  "local_path_to_directory",
  ...
]
type = "plain"
overhead = 0.1

[[disks]]
name = "disk2"
remote_mount = "/mnt/disk2"
files = [
  "local_path_to_file",
  "local_path_to_directory",
  ...
]
type = "enc"
username = "ubuntu"
overhead = 0
```
Options for each additional disk:
- `name` unique name for the disk in the current step
- `remote_mount` where the data will be available once the VM starts
- `files` is an array of local path for files and directories
- `type` is the kind of protection:
  - `plain` no encryption
  - `enc` LUKS encryption
  - `integ` LUKS encryption with integritiy protection
- `username` is the owner of the file/directory inside the VM
- `overhead` is the percentage of additional space to reserve in the disk

Once you prepare the file you can just give the command:
```bash
sudo stee prepare-data --step_name test_SNP \
--data_file path_to_config_data.toml 
```

All the keys for the encryption and/or integrity protection will be generated at the moment and managed securely by SimpliciTEE.

*Note*: This command requires root privileges. Run it with `sudo`, e.g. `sudo stee prepare-data --step_name test_SNP --data_file path_to_config_data.toml`.

### `move` command
When you are ready to move your VM to the remote provider you can give the following command:
```bash
stee move --step_name test_SNP \
--copy_tool rsync \
--plain_image \
--enc_image \
--integ_image \
--disks
```
Parameters:
- `copy_tool` can be `scp` or `rsync`. `rsync` must be supported by remote party.
- `plain_image` flag for move the plain image in the remote location.
- `enc_image` flag for move the encrypted image in the remote location.
- `integ_image` flag for move the integrity protected image in the remote location.
- `disks` flag for move generated additional disks in the remote location.

### `clean` command
For delete a step in irreversible manner you can give the following command:
```bash
stee clean --step_name test_SNP \
--local
--remote
```
Parameters:
- `local` flag to remove locally the step. If you remove only locally, you will not able to remove remotely (the configuration file is deleted)
- `remote` flag to remove remotely the step.

## Runtime phase
These commands manage and interact with the remote VM. For highlighting this, all the runtime commands take the `step_name` as argument (this means that is not necessary to use `--step_name` parameter). 

### `start` command
Once your VM is in the remote side, you can start it with:
```bash
stee start test_SNP \
--vcpu 8 \
--memory 8192 \
--ip_address 192.168.122.100 \
--mac_address 52:54:00:12:34:56 \
--fde enc
```
Parameters:
- `vcpu` Number of vCPUs to allocate for the VM.
- `memory` Amount of memory to allocate for the VM in MB.
- `ip_address` Static IP address to assign to the VM.
- `mac_address` MAC address to assign to the VM.
- `fde` takes as value: `plain` for unencrypted, `enc` for encrypted and `integ` for integrity-protected encrypted image

For testing purpose, it is possible to add extra options with `--extra key=value`.
Extra options supported:
- `--extra nocc=y` to disable the hardware protection also in VMs that can enable it.

### `stop` command
To shutdown the VM use:
```bash
stee stop test_SNP \
--force
```
Parameters:
- `force` flag to find remotely the PID of the VM and directly kill it. Without that flag activa, it is send a gracefully signal of shutdown to the VM.

### `exec` command
To execute an arbitrary command in the VM use:
```bash
stee exec test_SNP \ 
--test \
--quiet \
--stdin \
-- "ls -la"
```
Parameters:
- `test`
- `quiet`
- `stdin`

### `attach` command
If you want to attach with an iterative shell to the remote VM, use:
```bash
stee attach test_SNP
```

### `copy` command
It is possible to copy from and on the VM with the following command:
```bash
stee copy test_SNP \
--local_file /path_local
--remote_file /path_remote
--tool rsync
--fetch
```
Parameters:
- `local_file` is the file that you want to copy (or where to fetch if `fetch` is enabled)
- `remote_file` is the file where to copy (or the file to copy if `fetch` is enabled)
- `tool` can be `scp` or `rsync`. `rsync` must be supported by the VM.
- `fetch` is a flag that indicates to fetch data locally.

### `inspect` command
For take runtime information on the remote VM, use:
```bash
stee inspect test_SNP --quiet
```

### `status` command
If you want to know the status of the VM, run:
```bash
stee status test_SNP \
--check_remote
```
Parameters:
- `check_remote` is a flag to check also the status of the remote VM. If it is not given then it is just checked the local configuration file.
- If you omit the argument of the step name (e.g. `test_SNP`) the check is done for all the steps.