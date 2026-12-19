# Setup phase

The setup phase builds the components needed to run a confidential workflow:

- attestation components;
- a base Ubuntu VM image; and
- a TEE-capable image with the measurement tool and virtual firmware.

From the repository root:

```bash
cd setup
make init
make att_build
make image_fetch
```

Grow the fetched image to a requested size:

```bash
SIZE_GB=SIZE make image_grow
```

Bake the image and its boot components:

```bash
TARGET_TEE=CHOICE make image_bake
TARGET_TEE=CHOICE make image_build_boot
```

Supported `TARGET_TEE` values are:

- `nocc` for a non-confidential image used for testing;
- `snp` for AMD SEV-SNP;
- `tdx` for Intel TDX.
