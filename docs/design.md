# Design phase

The design phase prepares a VM and its data for execution on a remote
provider. Step configuration is stored under `~/.simplicitee`.

Design commands live under the `stee step` group and take the step name as a
positional argument.

## `stee step init`

Initialize a step and create its `conf.toml`:

```bash
stee step init test_SNP \
  --ssh_config_path ~/.ssh/config \
  --host_name santis-2.maas \
  --hypervisor /usr/local/bin/qemu-system-x86_64 \
  --home_folder /home/ubuntu/csp_home \
  --hardware_type snp
```

The step name is optional and, when omitted, falls back to a timestamp. The
SSH host must be resolvable from the supplied SSH configuration. OpenSSH proxy
jumps are supported. `hardware_type` can be `nocc`, `snp`, or `tdx`;
hardware-specific options such as `--cpu_family EPYC-v4` may also be supplied.

## `stee step prepare-image`

`init` creates cloud-init `user-data` and `meta-data` files in
`~/.simplicitee/steps/STEP_NAME/`. Prepare the image locally with:

```bash
stee step prepare-image test_SNP \
  --ncpu 4 \
  --memory 4096 \
  --hostname test_SNP \
  --username ubuntu \
  --ssh_key ~/.ssh/id_ed25519.pub \
  --ssh_key ~/.ssh/id_rsa.pub \
  --password 1234
```

`--password` is intended for testing configurations. If cloud-init has already
been used, run `sudo cloud-init clean` and reboot before preparing the image
again.

## `stee step encrypt-image`

Encrypt the VM disk with LUKS and a generated key:

```bash
sudo stee step encrypt-image test_SNP --integrity
```

The `--integrity` option enables integrity protection (for example,
`hmac-sha256`). Integrity-protected images consume the full virtual disk size
during creation.

## `stee step prepare-data`

Create additional data disks from a TOML configuration:

```toml
[[disks]]
name = "disk1"
remote_mount = "/mnt/disk1"
files = ["local_path_to_file", "local_path_to_directory"]
type = "plain"
overhead = 0.1

[[disks]]
name = "disk2"
remote_mount = "/mnt/disk2"
files = ["local_path_to_file", "local_path_to_directory"]
type = "enc"
username = "ubuntu"
overhead = 0
```

`type` is `plain`, `enc`, or `integ`; `username` controls ownership inside the
VM, and `overhead` reserves additional disk space:

```bash
sudo stee step prepare-data test_SNP \
  --data_file path_to_config_data.toml
```

Encryption and integrity keys are generated and managed by SimpliciTEE.

## `stee step move`

Copy selected images and data disks to the remote provider:

```bash
stee step move test_SNP \
  --copy_tool rsync \
  --plain_image \
  --enc_image \
  --integ_image \
  --disks
```

`--copy_tool` can be `scp` or `rsync`; the latter must be available remotely.
The image and disk flags select which artifacts to copy.

## `stee step clean`

Irreversibly remove a step locally, remotely, or both:

```bash
stee step clean test_SNP --local --remote
```

Removing only the local step deletes its configuration and prevents later
remote cleanup.
