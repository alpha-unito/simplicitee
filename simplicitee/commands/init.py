import os
from datetime import datetime
import logging

from simplicitee import CONF_FOLDER, CONF_FILE_NAME
from simplicitee.utils.configuration_file import *
from simplicitee.utils import get_logger
log = get_logger('simplicitee', level=logging.DEBUG)

def init(ssh_config_path, host_name, home_folder, hardware_type, suffix_step_name=""):
    """
    Initialize a new configuration file in the CONF_FOLDER.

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
    # Create a folder named with the current timestamp
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    folder_path = os.path.join(CONF_FOLDER, timestamp + suffix_step_name)
    os.makedirs(folder_path, exist_ok=True)

    # Define the file name as 'conf.toml' inside the timestamp folder
    file_path = os.path.join(folder_path, CONF_FILE_NAME)

    print(f"Creating configuration file: {file_path}")
    # Create a new config
    mgr = ConfigManager(file_path)
    cfg = mgr.populate_empty()
    cfg = mgr.update("ssh_config.path", ssh_config_path)
    cfg = mgr.update("ssh_config.host", host_name)
    cfg = mgr.update("ssh_config.remote_home", home_folder)
    cfg = mgr.update("attestation.kbs_url", "http://127.0.0.1:8080")
    cfg = mgr.update("attestation.kbs_client", "/etc/simplicitee/kbs-client")
    cfg = mgr.update("attestation.kbs_admin_key", "/etc/simplicitee/private.key")
    cfg = mgr.set_hardware_type(hardware_type)
    log.info(f"Configuration initialized in {file_path}")
    return timestamp