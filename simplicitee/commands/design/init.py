import os
from datetime import datetime
from shutil import copy2, rmtree
import logging

from simplicitee import *
from simplicitee.utils.configuration_file import *
from simplicitee.utils import get_logger
log = get_logger('simplicitee', level=logging.INFO)

def init(ssh_config_path, host_name, home_folder, hardware_type, prefix_step_name=""):
    """
    Initialize a new configuration file in the SIMPLICITEE_STEPS_FOLDER.

    This function creates a new folder named with the current timestamp
    and stores a configuration file named 'conf.toml' inside it. The file
    contains SSH configuration details.

    Args:
        ssh_config_path (str): Path to the SSH configuration file.
        host_name (str): Host name for the SSH connection.
        suffix_step_name (str, optional): Optional step suffix name (not used in file naming).

    Returns:
        str: The timestamp used for the folder name, or None if an error occurs.
    """
    # if prefix_step_name is provided, use it as name, else use timestamp
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    if prefix_step_name:
        folder_name = prefix_step_name
    else:
        folder_name = timestamp
    step_folder_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, folder_name)
    
    # if the folder already exists, log an error and return
    if os.path.exists(step_folder_path):
        log.error(f"Folder already exists: {step_folder_path}")
        return timestamp
    os.makedirs(step_folder_path, exist_ok=True)

    # Define the file name as 'conf.toml' inside the timestamp folder
    file_path = os.path.join(step_folder_path, SIMPLICITEE_STEP_CONF_FILENAME)

    try:
        # Create a new config
        log.info(f"Creating configuration file: {file_path}")
        mgr = ConfigManager(file_path)
        cfg = mgr.populate_empty()
        cfg = mgr.update("ssh_config.path", ssh_config_path)
        cfg = mgr.update("ssh_config.host", host_name)
        cfg = mgr.update("ssh_config.remote_home", home_folder)
        cfg = mgr.update("attestation.kbs_url", "http://127.0.0.1:8080")
        cfg = mgr.update("attestation.kbs_client", SIMPLICITEE_KBS_CLIENT)
        cfg = mgr.update("attestation.kbs_admin_key", SIMPLICITEE_AUTH_PRIVATE_KEY)
        cfg = mgr.set_hardware_type(hardware_type)

        # based on hardware_type copy the right image in the step folder
        if hardware_type == "nocc":
            # log.info(f"Copying NOCC image to {step_folder_path}")
            # path_image = os.path.join(SIMPLICITEE_NOCC_FOLDER, SIMPLICITEE_IMAGE_NAME)
            # copy2(path_image, step_folder_path)
            log.info(f"Copying OVMF files to {step_folder_path}")
            path_ovmf_code = os.path.join(SIMPLICITEE_NOCC_FOLDER, SIMPLICITEE_OVMF_NAME)
            copy2(path_ovmf_code, step_folder_path)            
        elif hardware_type == "snp":
            # log.info(f"Copying SNP image to {step_folder_path}")
            # path_image = os.path.join(SIMPLICITEE_SNP_FOLDER, SIMPLICITEE_IMAGE_NAME)
            # copy2(path_image, step_folder_path)
            log.info(f"Copying OVMF files to {step_folder_path}")
            path_ovmf_code = os.path.join(SIMPLICITEE_SNP_FOLDER, SIMPLICITEE_OVMF_NAME)
            copy2(path_ovmf_code, step_folder_path)
        else:
            log.error(f"Unknown hardware type '{hardware_type}'. No image copied.")
            return timestamp

        log.info(f"Configuration initialized in {file_path}")
        return timestamp
    except Exception as e:
        log.error(f"Error initializing the step, cleaning the step folder: {e}")
        if os.path.exists(step_folder_path):
            rmtree(step_folder_path)
        return timestamp