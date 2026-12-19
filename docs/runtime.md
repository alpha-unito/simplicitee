# Runtime phase

Runtime commands manage a remote VM. They take the step name as a positional
argument.

## `start`

```bash
stee start test_SNP \
  --vcpu 8 \
  --memory 8192 \
  --ip_address 192.168.122.100 \
  --mac_address 52:54:00:12:34:56 \
  --fde enc
```

`--fde` selects `plain`, `enc`, or `integ`. For testing, use
`--extra nocc=y` to disable hardware protection.

## `stop`

```bash
stee stop test_SNP --force
```

Without `--force`, the VM receives a graceful shutdown request. With it,
SimpliciTEE finds and kills the remote VM process.

## `exec`

Execute a command in the VM:

```bash
stee exec test_SNP --test --quiet --stdin -- "ls -la"
```

## `attach`

Open an interactive shell:

```bash
stee attach test_SNP
```

## `copy`

Copy files to or from the VM:

```bash
stee copy test_SNP \
  --local_file /path_local \
  --remote_file /path_remote \
  --tool rsync \
  --fetch
```

`--fetch` reverses the transfer direction. Both `scp` and `rsync` are
supported, provided `rsync` is installed on the VM when selected.

## `inspect`

Show runtime information:

```bash
stee inspect test_SNP --quiet
```

## `status`

Check local configuration and, optionally, the remote VM:

```bash
stee status test_SNP --check_remote
```

Omit the step name to check all configured steps.
