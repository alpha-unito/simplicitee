"""Helpers for issuing commands against the Key Broker Service (KBS).

Centralizes the repeated `kbs-client ... config` invocations that were
copy-pasted across the design/runtime command modules.
"""

from logging import Logger

from simplicitee.utils.ssh import execute_local_command


def apply_kbs_resource_policy(
    kbs_client: str,
    kbs_cert: str,
    kbs_url: str,
    auth_private_key: str,
    policy_file: str,
    logger: Logger | None = None,
) -> None:
    """Apply a Rego resource policy file to the KBS."""
    execute_local_command(
        [
            kbs_client,
            "--cert-file",
            kbs_cert,
            "--url",
            kbs_url,
            "config",
            "--auth-private-key",
            auth_private_key,
            "set-resource-policy",
            "--policy-file",
            policy_file,
        ],
        logger=logger,
    )


def provision_kbs_resource(
    kbs_client: str,
    kbs_cert: str,
    auth_private_key: str,
    resource: str,
    resource_file: str,
    logger: Logger | None = None,
    kbs_url: str = "https://127.0.0.1:4433",
) -> None:
    """Provision a resource to the KBS."""
    execute_local_command(
        [
            kbs_client,
            "--cert-file",
            kbs_cert,
            "--url",
            kbs_url,
            "config",
            "--auth-private-key",
            auth_private_key,
            "set-resource",
            "--path",
            resource,
            "--resource-file",
            resource_file,
        ],
        logger=logger,
    )
