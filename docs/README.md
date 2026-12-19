# SimpliciTEE documentation

SimpliciTEE prepares, builds, and manages confidential virtual machines on
remote infrastructures. The lifecycle has three phases:

1. **Setup**: build attestation components and TEE-capable base images.
2. **Design**: prepare a VM image and data for a specific application step.
3. **Runtime**: manage and interact with a running remote CVM.

## Guides

- [Installation and local requirements](installation.md)
- [Cloud/provider requirements](cloud.md)
- [Setup phase](setup.md)
- [Design phase and commands](design.md)
- [Runtime phase and commands](runtime.md)

The [StreamFlow plugin](../streamflow/plugins/unito/simplicitee/) is installed
with the optional `streamflow` dependency. Contribution instructions are in
[`CONTRIBUTING.md`](../CONTRIBUTING.md).
