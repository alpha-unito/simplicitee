# Setup phase

The setup phase builds the components needed to run a confidential workflow:

- the local SimpliciTEE directory layout;
- attestation components;
- a base Ubuntu VM image; and
- a TEE-capable image with the measurement tool and virtual firmware.

The setup phase is implemented in Python and exposed through the `stee` CLI,
so no `make` targets are needed.

## Environment initialization

Create the `~/.simplicitee` layout:

```bash
stee init
```

## Attestation components

Build the attestation services (KBS, Attestation Service, RVPS) and the
`kbs-client` binary. Pass the IP of the host where the services will run:

```bash
stee attestation build --host_ip HOST_IP
```

Manage the running services:

```bash
stee attestation start
stee attestation status
stee attestation stop
```

Remove the built components and their data:

```bash
stee attestation clean
```

## Base image

Download the base Ubuntu cloud image, then grow it to a requested size:

```bash
stee image fetch
stee image grow --size_gb SIZE
```

`grow` defaults to 30 GB when `--size_gb` is omitted. Remove the downloaded
base image with `stee image clean` (without `--tee`). `grow` and the other
commands that operate on block devices (`bake`, `shrink`) need privileges: if
a permission error occurs, re-run the command with `sudo`, for example
`sudo stee image grow --size_gb SIZE`.

## TEE image

Bake the image and its boot components for a target TEE:

```bash
stee image bake --tee CHOICE
stee image build_boot --tee CHOICE
stee image shrink --tee CHOICE
```

Supported `--tee` values are:

- `nocc` for a non-confidential image used for testing;
- `snp` for AMD SEV-SNP;
- `tdx` for Intel TDX.

`shrink` zeros free space and recompresses the baked image. `stee image clean
--tee CHOICE` removes a TEE-specific image.
