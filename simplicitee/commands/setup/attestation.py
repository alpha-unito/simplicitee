"""Build, run, and clean the SimpliciTEE attestation infrastructure."""

from __future__ import annotations

import logging
import os
import shutil
from importlib.resources import files
from pathlib import Path

from simplicitee import STEE_AS_PORT, STEE_KBS_PORT
from simplicitee.utils import get_logger, paths
from simplicitee.utils.exception import SimpliciTEEError
from simplicitee.utils.paths import require_tools
from simplicitee.utils.ssh import execute_local_command
from simplicitee.version import STEE_VERSION_RUST, STEE_VERSION_TRUSTEE

log = get_logger("simplicitee", level=logging.INFO)

_DEBUG = True

# Placeholders used by the configuration templates.
_AS_IP = "AS_IP"
_AS_PORT = "AS_PORT"
_KBS_IP = "KBS_IP"
_KBS_PORT = "KBS_PORT"
_KBS_CERT = "KBS_CERTIFICATE_STRING"

_SAN_CONFIG = """[ req ]
distinguished_name = req_distinguished_name
req_extensions = v3_req
prompt = no

[ req_distinguished_name ]
CN = KBS Server

[ v3_req ]
basicConstraints = CA:FALSE
keyUsage = digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = @alt_names

[ alt_names ]
IP.1 = 127.0.0.1
IP.2 = {host_ip}
DNS.1 = localhost
"""


def _copy_template(name: str, destination: str) -> None:
    """Copy a packaged template to ``destination`` (pure Python copy)."""
    shutil.copy2(_template_path(name), destination)


def _generate_ca_and_server_cert(host_ip: str) -> None:
    """Generate the local root CA and the KBS server certificate with SANs."""
    attestation_dir = paths.get_attestation_dir()
    ca_key = os.path.join(attestation_dir, "ca.key")
    kbs_server_key = os.path.join(attestation_dir, "kbs_server.key")
    kbs_csr = os.path.join(attestation_dir, "kbs_server.csr")
    kbs_server_cert = os.path.join(attestation_dir, "kbs_server.crt")

    log.info("Generating local root CA key for KBS")
    execute_local_command(["openssl", "genrsa", "-out", ca_key, "4096"], logger=log)
    log.info("Generating local root CA certificate for KBS")
    execute_local_command(
        [
            "openssl",
            "req",
            "-x509",
            "-new",
            "-nodes",
            "-key",
            ca_key,
            "-sha256",
            "-days",
            "3650",
            "-subj",
            "/CN=Local KBS Dev CA",
            "-out",
            paths.get_ca_cert(),
        ],
        logger=log,
    )
    log.info("Generating KBS server key")
    execute_local_command(
        ["openssl", "genrsa", "-out", kbs_server_key, "2048"], logger=log
    )

    ext_file = os.path.join(attestation_dir, "kbs_server_ext.cnf")
    log.info("Writing OpenSSL SAN config to %s (HOST_IP=%s)", ext_file, host_ip)
    Path(ext_file).write_text(_SAN_CONFIG.format(host_ip=host_ip), encoding="utf-8")

    log.info("Generating KBS server CSR with SANs (127.0.0.1 and %s)", host_ip)
    execute_local_command(
        [
            "openssl",
            "req",
            "-new",
            "-key",
            kbs_server_key,
            "-out",
            kbs_csr,
            "-config",
            ext_file,
        ],
        logger=log,
    )
    log.info("Signing KBS server certificate with local CA (including SANs)")
    execute_local_command(
        [
            "openssl",
            "x509",
            "-req",
            "-in",
            kbs_csr,
            "-CA",
            paths.get_ca_cert(),
            "-CAkey",
            ca_key,
            "-CAcreateserial",
            "-out",
            kbs_server_cert,
            "-days",
            "3650",
            "-sha256",
            "-extensions",
            "v3_req",
            "-extfile",
            ext_file,
        ],
        logger=log,
    )


def _read_template(name: str) -> str:
    """Read a packaged template as text."""
    return _template_path(name).read_text(encoding="utf-8")


def _template_path(name: str) -> Path:
    """Return the packaged template file for ``name``."""
    path = files("simplicitee.commands.setup").joinpath("templates").joinpath(name)
    assert isinstance(path, Path)
    return path


def build(host_ip: str) -> None:
    """Build the attestation services and the ``kbs-client`` binary.

    Args:
        host_ip: The IP of the host where the attestation services will run.
    """
    require_tools("openssl", "docker", "git")

    if not host_ip:
        raise SimpliciTEEError(
            "No host IP provided for attestation services. "
            "Usage: stee attestation build --host_ip <host-ip>"
        )

    trustee_dir = paths.get_trustee_dir()
    if os.path.isdir(trustee_dir):
        log.info(
            "trustee repository already exists at %s, "
            "if you want to re-build it run 'stee attestation clean'",
            trustee_dir,
        )
        return

    attestation_dir = paths.get_attestation_dir()
    os.makedirs(attestation_dir, exist_ok=True)
    kbs_config = os.path.join(attestation_dir, "kbs_config.toml")

    # Copy/derive the guest configuration files.
    log.info("Copying configuration files to %s", attestation_dir)
    _copy_template("unlock_disks.sh", paths.get_unlock_disks_script())
    Path(paths.get_aa_file()).write_text(
        _read_template("aa_template.toml")
        .replace(_AS_IP, host_ip)
        .replace(_AS_PORT, str(STEE_AS_PORT))
        .replace(_KBS_IP, host_ip)
        .replace(_KBS_PORT, str(STEE_KBS_PORT)),
        encoding="utf-8",
    )
    Path(paths.get_cdh_file()).write_text(
        _read_template("cdh_template.toml")
        .replace(_KBS_IP, host_ip)
        .replace(_KBS_PORT, str(STEE_KBS_PORT)),
        encoding="utf-8",
    )
    _copy_template("kbs_config.toml", kbs_config)
    _copy_template(
        "resource_policy.rego", os.path.join(attestation_dir, "resource_policy.rego")
    )
    _copy_template(
        "attestation_policy.rego",
        os.path.join(attestation_dir, "attestation_policy.rego"),
    )

    log.info("Cloning trustee repository")
    execute_local_command(
        [
            "git",
            "clone",
            "--branch",
            STEE_VERSION_TRUSTEE,
            "--single-branch",
            "https://github.com/confidential-containers/trustee.git",
            trustee_dir,
        ],
        logger=log,
    )

    # Apply the RTMR0 replay patch.
    log.info("Applying patches to trustee codebase")
    execute_local_command(
        ["git", "apply", str(_template_path("kbs.patch"))], cwd=trustee_dir, logger=log
    )

    # Replace the admin keypair and the initial KBS config.
    log.info("Generating new admin keypair")
    for command in (
        [
            "openssl",
            "genpkey",
            "-algorithm",
            "ed25519",
            "-out",
            paths.get_initial_auth_private_key(),
        ],
        [
            "openssl",
            "pkey",
            "-in",
            paths.get_initial_auth_private_key(),
            "-pubout",
            "-out",
            os.path.join(paths.get_trustee_dir(), "kbs", "config", "public.pub"),
        ],
    ):
        execute_local_command(["sudo", *command], logger=log)
    initial_kbs_config = os.path.join(
        paths.get_trustee_dir(), "kbs", "config", "docker-compose", "kbs-config.toml"
    )
    log.info("Replacing kbs config file at %s", initial_kbs_config)
    os.remove(initial_kbs_config)
    shutil.copy2(kbs_config, initial_kbs_config)

    # Generate the local root CA and the KBS server certificate.
    _generate_ca_and_server_cert(host_ip)

    # Point the Docker Compose template at the generated key/cert files.
    log.info("Replacing the Docker Compose template to enable HTTPS for KBS")
    compose_content = _read_template("docker_compose_template.yml")
    compose_content = compose_content.replace(
        "LOCAL_KBS_SERVER_KEY_PATH",
        os.path.join(attestation_dir, "kbs_server.key"),
    ).replace(
        "LOCAL_KBS_SERVER_CERT_PATH",
        os.path.join(attestation_dir, "kbs_server.crt"),
    )
    compose_path = os.path.join(trustee_dir, "docker-compose.yml")
    with open(compose_path, "w", encoding="utf-8") as compose_file:
        compose_file.write(compose_content)

    # Inject the CA certificate body into aa.toml / cdh.toml (trusted root).
    log.info(
        "Updating Attestation Agent and Confidential Data Hub configuration "
        "files to include KBS CA certificate"
    )
    with open(paths.get_ca_cert(), encoding="utf-8") as cert_file:
        cert_lines: list[str] = []
        inside_cert = False
        for cert_line in cert_file:
            cert_line = cert_line.strip()
            if cert_line == "-----BEGIN CERTIFICATE-----":
                inside_cert = True
                continue
            if cert_line == "-----END CERTIFICATE-----":
                break
            if inside_cert:
                cert_lines.append(cert_line)
    certificate_body = "".join(cert_lines)
    for config_path in (paths.get_aa_file(), paths.get_cdh_file()):
        text = Path(config_path).read_text(encoding="utf-8")
        Path(config_path).write_text(
            text.replace(_KBS_CERT, certificate_body), encoding="utf-8"
        )

    # Build and start the containers, then build kbs-client.
    log.info("Pulling trustee components")
    execute_local_command(
        ["docker", "compose", "build", "kbs"], cwd=trustee_dir, logger=log
    )
    execute_local_command(
        ["docker", "compose", "up", "-d"], cwd=trustee_dir, logger=log
    )

    log.info("Building kbs-client in %s", paths.get_kbs_client_binary())
    # The host may not have a Rust toolchain (and the required libtss2-dev
    # system packages), so we build kbs-client inside a container instead.
    execute_local_command(
        [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{trustee_dir}:/work",
            "-w",
            "/work",
            f"rust:{STEE_VERSION_RUST.removeprefix('v')}",
            "bash",
            "-lc",
            (
                "apt-get update >/dev/null && "
                "apt-get install -y --no-install-recommends build-essential "
                "pkg-config libtss2-dev >/dev/null && "
                "cargo build -p kbs-client --release"
            ),
        ],
        logger=log,
        check=False,
    )

    kbs_client = paths.get_kbs_client_binary()
    if os.access(kbs_client, os.X_OK):
        log.info("Built kbs-client at %s", kbs_client)
        execute_local_command(["sudo", "chown", "root:root", kbs_client], logger=log)
        execute_local_command(["sudo", "chmod", "4755", kbs_client], logger=log)
    else:
        raise SimpliciTEEError(
            f"Build finished but {kbs_client} is still missing or not executable"
        )


def clean() -> None:
    """Stop and remove Trustee components, then clear the attestation dir."""
    trustee_dir = paths.get_trustee_dir()
    if os.path.isdir(trustee_dir):
        require_tools("docker")
        log.info("Removing trustee components")
        execute_local_command(
            ["docker", "compose", "down", "--rmi", "all"],
            logger=log,
            cwd=trustee_dir,
        )
        log.info("Removing trustee build dir %s", trustee_dir)
        # A root-owned tree raises PermissionError here; the CLI turns it into a
        # hint to re-run with sudo. Don't swallow it (ignore_errors) so the
        # failure is visible instead of silently leaving artifacts behind.
        shutil.rmtree(trustee_dir)
    for child in Path(paths.get_attestation_dir()).glob("*"):
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()


def start() -> None:
    """Start the Trustee services and set the default attestation policies."""
    require_tools("docker")
    trustee_dir = paths.get_trustee_dir()
    if not os.path.isdir(trustee_dir):
        raise SimpliciTEEError(
            f"Trustee directory not found at {trustee_dir}. Run `stee attestation build` first."
        )

    running = execute_local_command(
        ["docker", "compose", "ps", "--status=running", "--services", "--quiet"],
        cwd=trustee_dir,
        check=False,
        capture_output=True,
        logger=log,
    )
    if running.stdout and running.stdout.strip():
        log.info(
            "trustee services are already running. "
            "If you want to re-start them run 'stee attestation stop' first"
        )
        return

    if _DEBUG:
        log.info("Starting trustee components in debug mode")
        with open(os.path.join(trustee_dir, "debug.env"), "w") as env_file:
            env_file.write("RUST_LOG=debug\n")
        execute_local_command(
            ["docker", "compose", "--env-file", "debug.env", "up", "-d"],
            cwd=trustee_dir,
            logger=log,
        )
    else:
        log.info("Starting trustee components in non-debug mode")
        execute_local_command(
            ["docker", "compose", "up", "-d"], cwd=trustee_dir, logger=log
        )

    log.info("Setting default attestation policy in KBS")
    policy_file = os.path.join(paths.get_attestation_dir(), "attestation_policy.rego")
    for policy_id in ("default_cpu", "default"):
        execute_local_command(
            [
                paths.get_kbs_client_binary(),
                "--cert-file",
                paths.get_ca_cert(),
                "--url",
                f"https://127.0.0.1:{STEE_KBS_PORT}",
                "config",
                "--auth-private-key",
                paths.get_initial_auth_private_key(),
                "set-attestation-policy",
                "--policy-file",
                policy_file,
                "--id",
                policy_id,
            ],
            logger=log,
            check=True,
        )
    log.info("trustee components started")


def status() -> None:
    """Show the status of the Trustee services."""
    require_tools("docker")
    trustee_dir = paths.get_trustee_dir()
    execute_local_command(["docker", "compose", "ps"], cwd=trustee_dir, logger=log)


def stop() -> None:
    """Stop the Trustee services."""
    require_tools("docker")
    trustee_dir = paths.get_trustee_dir()
    log.info("Stopping trustee components")
    execute_local_command(["docker", "compose", "stop"], cwd=trustee_dir, logger=log)
    log.info("trustee components stopped")
