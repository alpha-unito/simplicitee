import logging
import os
from datetime import datetime
from importlib.resources import as_file, files
from shutil import copy2, rmtree

from simplicitee import (
    STEE_DIRECT_INITRD,
    STEE_DIRECT_KERNEL,
    STEE_IMAGE_NAME,
    STEE_OVMF_NAME,
)
from simplicitee.utils import get_logger, paths
from simplicitee.utils.configuration_file import ConfigManager, HardwareType
from simplicitee.utils.exception import (
    ConfigurationError,
    SimpliciTEEError,
    ValidationError,
)

log = get_logger("simplicitee", level=logging.INFO)


def init(
    ssh_config_path: str,
    host_name: str,
    home_folder: str,
    hardware_type: HardwareType,
    hypervisor: str = "/usr/bin/qemu-system-x86_64",
    step_name: str = "",
    hardware_opts: dict[str, str | int] | None = None,
) -> None:
    """
    Initialize a new configuration file in the steps folder.

    This function creates a new folder named with the current timestamp
    and stores a configuration file named 'conf.toml' inside it. The file
    contains SSH configuration details.

    Args:
        ssh_config_path (str): Path to the SSH configuration file.
        host_name (str): Host name for the SSH connection.
        step_name (str, optional): Optional step name to use instead of timestamp.
    """
    # if step_name is provided, use it as name, else use timestamp
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    if step_name:
        folder_name = step_name
    else:
        folder_name = timestamp
    step_folder_path = paths.get_step_folder(folder_name)

    # if the folder already exists, log an error and return
    if os.path.exists(step_folder_path):
        raise ConfigurationError(f"Folder already exists: {step_folder_path}")

    # Validate hardware-specific options before creating any folder or file
    hardware_opts = hardware_opts or {}
    match hardware_type:
        case "snp":
            if not hardware_opts.get("cpu_family"):
                raise ValidationError(
                    "For SNP hardware type, 'cpu_family' must be provided in hardware_opts."
                )
        case "tdx":
            if "cid" not in hardware_opts:
                hardware_opts["cid"] = 0
        case "nocc":
            pass
        case _:
            raise ValidationError(
                f"Unsupported hardware type: {hardware_type!r}. "
                "Expected one of 'nocc', 'snp', or 'tdx'."
            )

    os.makedirs(step_folder_path, exist_ok=True)

    # Define the file name as 'conf.toml' inside the timestamp folder
    file_path = paths.get_step_config_file(folder_name)

    try:
        # Create a new config
        log.info(f"Creating configuration file: {file_path}")
        mgr = ConfigManager(file_path)
        mgr.populate_empty(hardware_type)
        mgr.update_many(
            {
                "remote_config.ssh_config_path": ssh_config_path,
                "remote_config.ssh_hostname": host_name,
                "remote_config.remote_home": home_folder,
                "remote_config.remote_hypervisor": hypervisor,
                "attestation.kbs_url": "https://127.0.0.1:4433",
                "attestation.kbs_client": os.path.join(
                    paths.get_home(),
                    "attestation",
                    "trustee",
                    "target",
                    "release",
                    "kbs-client",
                ),
                "attestation.kbs_admin_key": os.path.join(
                    paths.get_home(),
                    "attestation",
                    "trustee",
                    "kbs",
                    "config",
                    "private.key",
                ),
                "attestation.kbs_cert_file": os.path.join(
                    paths.get_home(), "attestation", "ca.crt"
                ),
            }
        )
        # Always pass hardware_opts to set_hardware_type
        mgr.set_hardware_type(hardware_type, **hardware_opts)

        # copy image, OVMF, kernel, and initrd into the step folder
        log.info(f"Copying {hardware_type} base artifacts to {step_folder_path}")
        for artifact in (
            STEE_IMAGE_NAME,
            STEE_OVMF_NAME,
            STEE_DIRECT_KERNEL,
            STEE_DIRECT_INITRD,
        ):
            copy2(
                os.path.join(paths.get_images_folder(hardware_type), artifact),
                step_folder_path,
            )

        # copy cloud-init template files to the step folder
        log.info(f"Copying cloud-init template files to {step_folder_path}")
        with as_file(
            files(__package__).joinpath("cloud_init_template").joinpath("user-data")
        ) as project_user_data:
            copy2(project_user_data, step_folder_path)
        with as_file(
            files(__package__).joinpath("cloud_init_template").joinpath("meta-data")
        ) as project_meta_data:
            copy2(project_meta_data, step_folder_path)

        log.info(f"Configuration initialized in {file_path}")
    except (OSError, ValidationError, ValueError) as e:
        log.error(f"Error initializing the step, cleaning the step folder: {e}")
        if os.path.exists(step_folder_path):
            rmtree(step_folder_path)
        raise SimpliciTEEError(f"Failed to initialize step: {e}") from e
