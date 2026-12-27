import os
import shutil
from functools import cache

from simplicitee import STEE_IMAGE_NAME
from simplicitee.utils.exception import SimpliciTEEError


@cache
def get_aa_file() -> str:
    """Return the generated attestation-agent configuration path."""
    return os.path.join(get_attestation_dir(), "aa.toml")


@cache
def get_attestation_dir() -> str:
    """Return the directory holding attestation artifacts under home."""
    return os.path.join(get_home(), "attestation")


@cache
def get_ca_cert() -> str:
    """Return the generated local root CA certificate path."""
    return os.path.join(get_attestation_dir(), "ca.crt")


@cache
def get_cdh_file() -> str:
    """Return the generated confidential-data-hub configuration path."""
    return os.path.join(get_attestation_dir(), "cdh.toml")


@cache
def get_home() -> str:
    """Return the SimpliciTEE home directory from STEE_HOME."""
    return os.path.expanduser(os.environ.get("STEE_HOME", "~/.simplicitee"))


@cache
def get_image_path() -> str:
    """Return the path of the downloaded base cloud image."""
    return os.path.join(get_images_base_dir(), STEE_IMAGE_NAME)


@cache
def get_image_tee_path(tee: str) -> str:
    """Return the path of the baked image for the given TEE."""
    return os.path.join(get_images_tee_dir(tee), STEE_IMAGE_NAME)


@cache
def get_images_base_dir() -> str:
    """Return the base images directory under home."""
    return os.path.join(get_home(), "images")


@cache
def get_images_folder(hardware_type: str) -> str:
    """Return the images folder for the given hardware type."""
    return os.path.join(get_images_base_dir(), hardware_type)


@cache
def get_images_tee_dir(tee: str) -> str:
    """Return the images subdirectory for the given TEE."""
    return get_images_folder(tee)


@cache
def get_initial_auth_private_key() -> str:
    """Return the trustee's in-repo admin private key path."""
    return os.path.join(get_trustee_dir(), "kbs", "config", "private.key")


@cache
def get_kbs_client_binary() -> str:
    """Return the path of the built kbs-client binary."""
    return os.path.join(get_trustee_dir(), "target", "release", "kbs-client")


@cache
def get_luks_key_path(integrity: bool) -> str:
    """Return the LUKS root key path, honoring integrity if requested."""
    if integrity:
        return "/run/confidential-containers/cdh/luks-root-integ.key"
    return "/run/confidential-containers/cdh/luks-root.key"


@cache
def get_step_config_file(step_name: str) -> str:
    """Return the configuration file path for the given step."""
    return os.path.join(get_step_folder(step_name), "conf.toml")


@cache
def get_step_folder(step_name: str) -> str:
    """Return the folder for the given step."""
    return os.path.join(get_steps_folder(), step_name)


@cache
def get_steps_folder() -> str:
    """Return the folder where steps' configuration/artifacts are stored."""
    return os.path.join(get_home(), "steps")


@cache
def get_trustee_dir() -> str:
    """Return the directory containing the cloned trustee repository."""
    return os.path.join(get_attestation_dir(), "trustee")


@cache
def get_unlock_disks_script() -> str:
    """Return the generated guest disk-unlock script path."""
    return os.path.join(get_attestation_dir(), "unlock_disks.sh")


def require_tools(*tools: str) -> None:
    """Verify that every required tool is available on PATH."""
    if missing := [tool for tool in tools if not shutil.which(tool)]:
        raise SimpliciTEEError(
            f"Missing tool{'s' if len(missing) > 1 else ''}: {', '.join(missing)}"
        )
