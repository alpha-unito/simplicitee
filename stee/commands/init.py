import os
from datetime import datetime

from stee import CONF_FOLDER
from utils.configuration_file import ConfigurationFile


def init(ssh_config_path, host_name, step_name=""):
    """
    Initialize a new configuration file in the CONF_FOLDER.

    This function creates a new TOML configuration file with a unique name
    based on the current timestamp and an optional step name. The file is
    stored in the CONF_FOLDER directory and contains SSH configuration details.

    Args:
        ssh_config_path (str): Path to the SSH configuration file.
        host_name (str): Host name for the SSH connection.
        step_name (str, optional): Optional step name to include in the file name.

    The configuration file will have the following structure:
    [ssh_config]
    path = STRING
    host = STRING
    """
    # Create the directory if it doesn't exist
    os.makedirs(CONF_FOLDER, exist_ok=True)

    # Define the file name with a timestamp and optional step name
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    file_name = f"{timestamp}_{step_name}.toml"

    # Ensure the file name is unique by appending a counter if necessary
    count = 1
    while os.path.exists(os.path.join(CONF_FOLDER, file_name)):
        file_name = f"{timestamp}_{count}_{step_name}.toml"
        count += 1

    print(f"Creating configuration file: {file_name}")

    # Use the ConfigurationFile class to manage the TOML file
    try:
        config = ConfigurationFile(file_name)
        config.set_ssh_config(path=ssh_config_path, host=host_name)
        print(f"Configuration file created successfully at {os.path.join(CONF_FOLDER, file_name)}")
    except Exception as e:
        print(f"Error creating configuration file: {e}")