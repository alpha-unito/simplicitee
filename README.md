# SimpliciTEE

SimpliciTEE is a Python tool for preparing, building, and managing confidential virtual machines (CVMs) on remote infrastructures. It hides the complexity of confidential-computing technologies such as [AMD SEV-SNP](https://www.amd.com/en/developer/sev.html) and [Intel TDX](https://www.intel.com/content/www/us/en/developer/tools/trust-domain-extensions/overview.html), and integrates with the [StreamFlow](https://streamflow.di.unito.it/) workflow management system to protect complex scientific workflows end to end.

SimpliciTEE separates the CVM lifecycle into setup, design, and runtime phases. See the [documentation index](docs/README.md) for installation, provider requirements, setup, and command reference.

## Use SimpliciTEE

Install SimpliciTEE and its optional StreamFlow integration from
[PyPI](https://pypi.org/project/simplicitee/) with `pip`:

```bash
pip install 'simplicitee[streamflow]'
```

Verify the command-line installation with:

```bash
stee --help
```

The required host tools and alternative installation details are documented
in [Installation and local requirements](docs/installation.md).

## Contribute to SimpliciTEE

For development information, see [CONTRIBUTING.md](CONTRIBUTING.md).
