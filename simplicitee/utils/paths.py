import os
from functools import cache


@cache
def get_home() -> str:
    """Return the simplicitee home directory from STEE_HOME."""
    return os.path.expanduser(os.environ.get("STEE_HOME", "~/.simplicitee"))


@cache
def get_steps_folder() -> str:
    """Return the folder where steps' configuration/artifacts are stored."""
    return os.path.join(get_home(), "steps")


@cache
def get_step_folder(step_name: str) -> str:
    """Return the folder for the given step."""
    return os.path.join(get_steps_folder(), step_name)


@cache
def get_step_config_file(step_name: str) -> str:
    """Return the configuration file path for the given step."""
    return os.path.join(get_step_folder(step_name), "conf.toml")


@cache
def get_images_folder(hardware_type: str) -> str:
    """Return the images folder for the given hardware type."""
    return os.path.join(get_home(), "images", hardware_type)


@cache
def get_luks_key_path(integrity: bool) -> str:
    """Return the LUKS root key path, honoring integrity if requested."""
    if integrity:
        return "/run/confidential-containers/cdh/luks-root-integ.key"
    return "/run/confidential-containers/cdh/luks-root.key"
