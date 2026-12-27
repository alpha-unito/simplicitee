# AGENTS.md

SimpliciTEE is Python tooling for preparing, building, and managing confidential VMs remotely over SSH. Read [`docs/README.md`](docs/README.md) for user-facing documentation. For development setup, checks, and contribution workflow, see [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Repository structure

- `simplicitee/cli.py` is the `stee` Click entrypoint; commands wrap async functions with `asyncio.run(...)`.
- `simplicitee/commands/design/` contains local step configuration, image, and data preparation commands.
- `simplicitee/commands/setup/` contains attestation and image provisioning logic (init, attestation, image, tee).
- `simplicitee/commands/runtime/` contains remote VM operations.
- `simplicitee/utils/` contains SSH, image, configuration, KBS, path, and logging helpers.
- `streamflow/` is the `SimpliciTEEStreamFlowPlugin` package.

## Important constraints

- `prepare_data` and `encrypt_image` operate on block devices, LUKS volumes, and mount points. They require explicit root privileges, for example `sudo stee step prepare-data ...`; do not add automatic elevation or reintroduce the removed `run_root` helper.
- Keep SSH operations on the OpenSSH binary through `run_ssh` and `create_ssh_command`. Do not replace them with `asyncssh`.
- Prefer standard-library file operations such as `os.chmod`, `os.makedirs`, `os.urandom`, `shutil.copy2`, and `shutil.copytree` over subprocesses for trivial file operations. Device, cryptsetup, filesystem, mount, and rsync operations remain external commands.
- SimpliciTEE supports Python 3.11–3.15. Format for Python 3.11 and follow `pyupgrade --py311-plus` conventions.
- `uv.lock` may drift after `uv run`. Do not include lockfile changes unless dependencies were intentionally changed.
- Strict mypy typing is enforced (see `[tool.mypy]` in `pyproject.toml`). Never use `object` as a catch-all value type; prefer concrete annotations (for example `-> str`, `dict[str, str]`, `tuple[str, int] | None`). When no concrete type is practical, fall back to `Any` rather than `object`. Avoid `# type: ignore` comments and `cast(...)`. Give full annotations to every function signature, including callbacks and private helpers. The `streamflow` plugin is intentionally excluded from the type-checking scope.

Never create a commit without explicit user authorization. When authorized, use a concise imperative subject matching the repository's existing style.

Related references: [`pyproject.toml`](pyproject.toml), [`Makefile`](Makefile), [`tox.ini`](tox.ini), and [`.github/workflows/ci-tests.yml`](.github/workflows/ci-tests.yml).
