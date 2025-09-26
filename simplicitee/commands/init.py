import os
from datetime import datetime

from simplicitee import CONF_FOLDER, CONF_FILE_NAME
from simplicitee.utils.cf import *


def init(ssh_config_path, host_name, home_folder, suffix_step_name=""):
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
    print("Created:", cfg.model_dump_json(indent=2))
    return timestamp