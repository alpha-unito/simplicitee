# Contribute to SimpliciTEE

## Development setup

Clone the repository and install all dependencies with [uv](https://docs.astral.sh/uv/):

```bash
git clone git@github.com:alpha-unito/simplicitee.git
cd simplicitee
uv sync --all-extras
```

The optional `streamflow` extra installs the SimpliciTEE StreamFlow plugin dependencies as well.

## Checks before opening a pull request

Run the repository's linting, type-checking, and compilation checks before opening a pull request:

```bash
uv run make format-check codespell-check
uv run make typing
python -m compileall -q simplicitee
```

The supported Python versions are 3.11 through 3.15. Use the existing `Makefile`, `pyproject.toml`, and [CI workflow](.github/workflows/ci-tests.yml) as the source of truth for automated checks.

### Code linting

Linting and formatting are checked with [ruff](https://docs.astral.sh/ruff/) and [black](https://black.readthedocs.io/) (targeting Python 3.11), and spelling with [codespell](https://github.com/codespell-project/codespell). The formatting and spelling checks apply to both the `simplicitee` and `streamflow` packages. Run the check locally with:

```bash
uv run make format-check codespell-check
```

To apply the suggested fixes in place instead, use `uv run make format codespell`; note that this reformats the source files.

### Type checking

SimpliciTEE is statically type-checked with [mypy](https://mypy.readthedocs.io/) under the `[tool.mypy]` configuration in `pyproject.toml`, which enforces `strict = true`. Code in the `simplicitee` package and its tests must use concrete types and must not fall back to `Any`. Run the check locally with:

```bash
uv run make typing
```

The `typing` target runs `mypy simplicitee tests`. The type-checking rules are enforced strictly: give full, concrete annotations to every function signature (including callbacks and private helpers); avoid `object`, `# type: ignore` comments and `cast(...)`, and use `Any` only when no concrete type is practical. The `streamflow` plugin is intentionally excluded from the type-checking scope, as StreamFlow is not typed yet.

### Tests

The repository currently has no substantive unit tests; `tests/` contains only the package initializer, so `uv run pytest` collects zero tests. Run it when adding or working with tests:

```bash
uv run pytest
```

## Documentation

User-facing installation and operation instructions are in [`docs/`](docs/README.md). In particular:

- [Installation and local requirements](docs/installation.md)
- [Cloud/provider requirements](docs/cloud.md)
- [Setup phase](docs/setup.md)
- [Design commands](docs/design.md)
- [Runtime commands](docs/runtime.md)

Open a pull request for changes and describe the behavior that changed, including the checks you ran locally. Only maintainers publish releases and update distribution metadata.
