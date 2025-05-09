from utils.ssh import execute_remote_command
from utils.configuration_file import ConfigurationFile
from stee import CONF_FOLDER
import os

def fetch_hardware(step_name):
    """
    Fetch hardware information from a remote machine and update the hardware.types in the TOML file.

    Args:
        step_name (str): The step name used to identify the right configuration folder in CONF_FOLDER. This folder contains the conf.toml file.

    The configuration file should have the following structure:
    [ssh_config]
    path = STRING
    host = STRING

    [hardware]
    types = [LIST of STRING]
    """

    # Define the path to the configuration file
    config_file_path = os.path.join(CONF_FOLDER, step_name, "conf.toml")

    # Load the configuration file
    config = ConfigurationFile(config_file_path)
    ssh_config = config.get_ssh_config()

    # Extract SSH configuration details
    ssh_config_path = ssh_config.get("path")
    host_name = ssh_config.get("host")

    if not ssh_config_path or not host_name:
        raise ValueError("SSH configuration is incomplete. Ensure 'path' and 'host' are set in the TOML file.")

    # Command to fetch hardware information
    command = "cat ~/.available_tee.txt"

    # Execute the command on the remote host
    try:
        output = execute_remote_command(ssh_config_path, host_name, command)
        hardware_types = output.splitlines()  # Split the output into a list of strings
        
        # remove empty strings
        hardware_types = [ht for ht in hardware_types if ht.strip()]

        # Remove existing hardware types
        config.data["hardware"]["types"] = []
        # Add new hardware types
        for hardware_type in hardware_types:
            config.add_hardware_type(hardware_type)

        print(f"Hardware types updated successfully in {config_file_path}")
    except Exception as e:
        print(f"Error fetching hardware information: {e}")