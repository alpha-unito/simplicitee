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
- `cargo`

Install the Python package with `uv`:

```bash
uv sync --all-extras
```

The `--all-extras` option also installs the optional StreamFlow integration.
The package exposes the `stee` command:

```bash
uv run stee --help
```

The `encrypt-image` and `prepare-data` commands operate on block devices,
LUKS volumes, and mount points, and `replicate` copies step folders while
preserving root-owned permissions. Run them explicitly with root privileges,
for example:

```bash
sudo stee encrypt-image ...
sudo stee prepare-data ...
sudo stee replicate ...
```
