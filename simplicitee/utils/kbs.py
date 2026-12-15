"""Helpers for issuing commands against the Key Broker Service (KBS).

Centralizes the repeated `kbs-client ... config` invocations that were
copy-pasted across the design/runtime command modules.
"""

from simplicitee.utils.ssh import execute_local_command


def apply_kbs_resource_policy(
    kbs_client,
    kbs_cert,
    kbs_url,
    auth_private_key,
    policy_file,
    logger=None,
):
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
    kbs_client,
    kbs_cert,
    auth_private_key,
    resource,
    resource_file,
    logger=None,
    kbs_url="https://127.0.0.1:4433",
):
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
