# AGENTS.md

SimpliciTEE is Python tooling for preparing, building, and managing
confidential VMs remotely over SSH. Read [`docs/README.md`](docs/README.md)
for user-facing documentation; this file contains repository-specific
instructions for coding agents.

## Development commands

```bash
uv sync --all-extras
uv run make format-check codespell-check
uv run make typing
uv run pytest
python -m compileall -q simplicitee
```

Include both `simplicitee` and `streamflow` in lint and typing checks. There
are currently no substantive unit tests, so `uv run pytest` collects zero
tests.

## Repository structure

- `simplicitee/cli.py` is the `stee` Click entrypoint; commands wrap async
  functions with `asyncio.run(...)`.
- `simplicitee/commands/design/` contains local setup and image/data
  preparation commands.
- `simplicitee/commands/runtime/` contains remote VM operations.
- `simplicitee/utils/` contains SSH, image, configuration, KBS, path, and
  logging helpers.
- `streamflow/` is the `SimpliciTEEStreamFlowPlugin` package.
- `setup/` contains shell-script infrastructure for attestation and image
  provisioning.

## Important constraints

- `prepare_data` and `encrypt_image` operate on block devices, LUKS volumes,
  and mount points. They require explicit root privileges, for example
  `sudo stee prepare-data ...`; do not add automatic elevation or reintroduce
  the removed `run_root` helper.
- Keep SSH operations on the OpenSSH binary through `run_ssh` and
  `create_ssh_command`. Do not replace them with `asyncssh`.
- Prefer standard-library file operations such as `os.chmod`, `os.makedirs`,
  `os.urandom`, `shutil.copy2`, and `shutil.copytree` over subprocesses for
  trivial file operations. Device, cryptsetup, filesystem, mount, and rsync
  operations remain external commands.
- SimpliciTEE supports Python 3.11–3.15. Format for Python 3.11 and follow
  `pyupgrade --py311-plus` conventions.
- `uv.lock` may drift after `uv run`. Do not include lockfile changes unless
  dependencies were intentionally changed.

## Before committing

Check `git status --short`, stage only intended files, and run the relevant
formatting, spelling, typing, and compilation checks. Never create a commit
without explicit user authorization. When authorized, use a concise
imperative subject matching the repository's existing style.

Related references: [`pyproject.toml`](pyproject.toml), [`Makefile`](Makefile),
[`tox.ini`](tox.ini), and
[`.github/workflows/ci-tests.yml`](.github/workflows/ci-tests.yml).
