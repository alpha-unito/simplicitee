# Contribute to SimpliciTEE

As a first step, clone SimpliciTEE from [GitHub](https://github.com/alpha-unito/simplicitee)
```bash
git clone git@github.com:alpha-unito/simplicitee.git
```

SimpliciTEE uses the [uv package manager](https://docs.astral.sh/uv/) to manage dependencies. If `uv` is not present on your system, you can install it as described in the [official documentation](https://docs.astral.sh/uv/getting-started/installation/).

Then, you can install all the required packages using the `uv sync` command

```bash
cd simplicitee
uv sync --all-extras
```

## Continuous Integration

SimpliciTEE relies on [GitHub Actions](https://github.com/features/actions) for Continuous Integration (CI) and Continuous Distribution (CD).
Only maintainers take care of the CD pipeline. In order to publish a new version of the software on PyPI and Docker Hub distributions, a maintainer only has to augment the version number in the `pyproject.toml` file and run a `uv sync --all-extras` command to update the `uv.lock` file accordingly.

Instead, everyone in the community can contribute to the SimpliciTEE codebase by opening a Pull Request (PR). Running the entire suite of SimpliciTEE tests is part of the CI pipeline.
However, it is also possible (and advisable) to run tests locally before opening a PR, as explained [below](#simplicitee-tests).

### SimpliciTEE tests
Some non regression tests are supplied using [pytest](https://docs.pytest.org/en/7.3.x/getting-started.html). You can execute all the available tests with the following command
```bash
uv run make test
```

Otherwise, you can execute only a specific test file. For example, to run the tests on a specific command, you can use
```bash
uv run pytest tests/test_command.py
```

### Code style
SimpliciTEE supports Python 3.11 to 3.15, so use compatible code features.

The SimpliciTEE code style complies with [PEP 8](https://peps.python.org/pep-0008/). You can verify that your PR respects the code style with the following command
```bash
uv run make format-check codespell-check
```

You can also apply the suggested changes in bulk with the following command
```bash
uv run make format codespell
```
Use it carefully as it modifies the target files in place to target Python 3.11+ (see the `Makefile`).
