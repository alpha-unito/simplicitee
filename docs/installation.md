# Installation and local requirements

SimpliciTEE runs locally on the user's machine and requires:

- Python 3.11 or newer
- Docker and Docker Compose
- `qemu-system-x86_64`
- `genisoimage`
- `cryptsetup`
- `rsync`
- `nbd`
- `openssl`

Install the Python package with `uv`:

```bash
uv sync --all-extras
```

The `--all-extras` option also installs the optional StreamFlow integration.
The package exposes the `stee` command:

```bash
uv run stee --help
```

The `step` commands `encrypt-image`, `prepare-data`, and `replicate` operate on
block devices, LUKS volumes, and mount points, and preserve root-owned
permissions. Run them explicitly with root privileges, for example:

```bash
sudo stee step encrypt-image ...
sudo stee step prepare-data ...
sudo stee step replicate ...
```
