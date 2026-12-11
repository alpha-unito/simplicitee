import logging
import os
from datetime import datetime
from importlib.resources import as_file, files
from shutil import copy2, rmtree

from simplicitee import *
from simplicitee.utils import get_logger
from simplicitee.utils.configuration_file import *

log = get_logger("simplicitee", level=logging.INFO)


def init(
    ssh_config_path,
    host_name,
    home_folder,
    hardware_type,
    hypervisor="/usr/bin/qemu-system-x86_64",
    step_name="",
    hardware_opts=None,
):
    """
    Initialize a new configuration file in the STEE_STEPS_FOLDER.

    This function creates a new folder named with the current timestamp
    and stores a configuration file named 'conf.toml' inside it. The file
    contains SSH configuration details.

    Args:
        ssh_config_path (str): Path to the SSH configuration file.
        host_name (str): Host name for the SSH connection.
        step_name (str, optional): Optional step name to use instead of timestamp.

    Returns:
        str: The timestamp used for the folder name, or None if an error occurs.
    """
    # if step_name is provided, use it as name, else use timestamp
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    if step_name:
        folder_name = step_name
    else:
        folder_name = timestamp
    step_folder_path = os.path.join(STEE_STEPS_FOLDER, folder_name)

    # if the folder already exists, log an error and return
    if os.path.exists(step_folder_path):
        log.error(f"Folder already exists: {step_folder_path}")
        return timestamp
    os.makedirs(step_folder_path, exist_ok=True)

    # Define the file name as 'conf.toml' inside the timestamp folder
    file_path = os.path.join(step_folder_path, STEE_STEP_CONF_FILENAME)

    try:
        # Create a new config
        log.info(f"Creating configuration file: {file_path}")
        mgr = ConfigManager(file_path)
        mgr.populate_empty(hardware_type)
        mgr.update("remote_config.ssh_config_path", ssh_config_path)
        mgr.update("remote_config.ssh_hostname", host_name)
        mgr.update("remote_config.remote_home", home_folder)
        mgr.update("remote_config.remote_hypervisor", hypervisor)
        mgr.update("attestation.kbs_url", "https://127.0.0.1:4433")
        mgr.update(
            "attestation.kbs_client",
            os.path.join(
                STEE_HOME,
                "attestation",
                "trustee",
                "target",
                "release",
                "kbs-client",
            ),
        )
        mgr.update(
            "attestation.kbs_admin_key",
            os.path.join(
                STEE_HOME,
                "attestation",
                "trustee",
                "kbs",
                "config",
                "private.key",
            ),
        )
        mgr.update(
            "attestation.kbs_cert_file",
            os.path.join(STEE_HOME, "attestation", "ca.crt"),
        )
        # Always pass hardware_opts to set_hardware_type
        hardware_opts = hardware_opts or {}
        mgr.set_hardware_type(hardware_type, **hardware_opts)

        # based on hardware_type copy the right image in the step folder
        match hardware_type:
            case "nocc":
                nocc_folder = os.path.join(STEE_HOME, "images", "nocc")
                log.info(f"Copying NOCC image to {step_folder_path}")
                path_image = os.path.join(nocc_folder, STEE_IMAGE_NAME)
                copy2(path_image, step_folder_path)
                log.info(f"Copying OVMF files to {step_folder_path}")
                path_ovmf_code = os.path.join(nocc_folder, STEE_OVMF_NAME)
                copy2(path_ovmf_code, step_folder_path)
                log.info(f"Copying direct kernel and initrd to {step_folder_path}")
                path_kernel = os.path.join(nocc_folder, STEE_DIRECT_KERNEL)
                copy2(path_kernel, step_folder_path)
                path_initrd = os.path.join(nocc_folder, STEE_DIRECT_INITRD)
                copy2(path_initrd, step_folder_path)
            case "snp":
                if not hardware_opts.get("cpu_family"):
                    log.error(
                        "For SNP hardware type, 'cpu_family' must be provided in hardware_opts."
                    )
                    return timestamp
                log.info(f"Copying SNP image to {step_folder_path}")
                path_image = os.path.join(STEE_SNP_FOLDER, STEE_IMAGE_NAME)
                copy2(path_image, step_folder_path)
                log.info(f"Copying OVMF files to {step_folder_path}")
                path_ovmf_code = os.path.join(STEE_SNP_FOLDER, STEE_OVMF_NAME)
                copy2(path_ovmf_code, step_folder_path)
                log.info(f"Copying direct kernel and initrd to {step_folder_path}")
                path_kernel = os.path.join(STEE_SNP_FOLDER, STEE_DIRECT_KERNEL)
                copy2(path_kernel, step_folder_path)
                path_initrd = os.path.join(STEE_SNP_FOLDER, STEE_DIRECT_INITRD)
                copy2(path_initrd, step_folder_path)
            case "tdx":
                if "cid" not in hardware_opts:
                    hardware_opts["cid"] = 0
                log.info(f"Copying TDX image to {step_folder_path}")
                path_image = os.path.join(STEE_TDX_FOLDER, STEE_IMAGE_NAME)
                copy2(path_image, step_folder_path)
                log.info(f"Copying OVMF files to {step_folder_path}")
                path_ovmf_code = os.path.join(STEE_TDX_FOLDER, STEE_OVMF_NAME)
                copy2(path_ovmf_code, step_folder_path)
                log.info(f"Copying direct kernel and initrd to {step_folder_path}")
                path_kernel = os.path.join(STEE_TDX_FOLDER, STEE_DIRECT_KERNEL)
                copy2(path_kernel, step_folder_path)
                path_initrd = os.path.join(STEE_TDX_FOLDER, STEE_DIRECT_INITRD)
                copy2(path_initrd, step_folder_path)
            case _:
                log.error(f"Unknown hardware type '{hardware_type}'. No image copied.")
                if os.path.exists(step_folder_path):
                    rmtree(step_folder_path)
                return timestamp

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
        return timestamp
    except OSError as e:
        log.error(f"Error initializing the step, cleaning the step folder: {e}")
        if os.path.exists(step_folder_path):
            rmtree(step_folder_path)
        return timestamp
