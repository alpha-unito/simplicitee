# Contribute to SimpliciTEE

## Development setup

Clone the repository and install all dependencies with
[uv](https://docs.astral.sh/uv/):

```bash
git clone git@github.com:alpha-unito/simplicitee.git
cd simplicitee
uv sync --all-extras
```

The optional `streamflow` extra installs the SimpliciTEE StreamFlow plugin
dependencies as well.

## Checks before opening a pull request

Run the repository's formatting, spelling, typing, and compilation checks:

```bash
uv run make format-check codespell-check
uv run make typing
python -m compileall -q simplicitee
```

The repository currently has no substantive unit tests; `tests/` contains only
the package initializer, so `uv run pytest` collects zero tests. Run it when
adding or working with tests:

```bash
uv run pytest
```

The supported Python versions are 3.11 through 3.15. Use the existing
`Makefile`, `pyproject.toml`, and
[CI workflow](.github/workflows/ci-tests.yml) as the source of truth for
automated checks.

## Documentation

User-facing installation and operation instructions are in
[`docs/`](docs/README.md). In particular:

- [Installation and local requirements](docs/installation.md)
- [Cloud/provider requirements](docs/cloud.md)
- [Setup phase](docs/setup.md)
- [Design commands](docs/design.md)
- [Runtime commands](docs/runtime.md)

Open a pull request for changes and describe the behavior that changed,
including the checks you ran locally. Only maintainers publish releases and
update distribution metadata.
