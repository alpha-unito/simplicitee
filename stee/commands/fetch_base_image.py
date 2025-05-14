import os
from pathlib import Path
from utils.configuration_file import ConfigurationFile
from utils.ssh import connect_with_jump_chain

from stee import CONF_FOLDER
CURATED_IMAGES_CONFIG_FILE = os.path.expanduser("~/.ssh/config")
CURATED_IMAGES_HOST_ALIAS = "santis-2.maas"
CURATED_IMAGES_FOLDER = "/etc/stee/curated_confidential_images/"

def fetch_base_image(step_name, hardware_type=None):
    """
    Fetch base image information based on the hardware type selected by the user or provided as a parameter.

    Args:
        step_name (str): The step name used to identify the configuration file in CONF_FOLDER.
        hardware_type (str, optional): The hardware type to use directly. If provided, skips user prompt.

    The function:
    - Reads the step_name file to collect available [hardware] types.
    - Uses the provided hardware_type or displays the hardware options to the user for selection.
    - Downloads the required files for the selected hardware from a remote machine.
    """
    # Load the configuration file
    config_file_path = os.path.join(CONF_FOLDER, step_name, "conf.toml")
    config = ConfigurationFile(config_file_path)
    hardware_types = config.get_hardware_types()

    if not hardware_types:
        print("No hardware types available in the configuration file.")
        return

    # Determine the selected hardware
    if hardware_type:
        if hardware_type not in hardware_types:
            print(f"Error: The specified hardware type '{hardware_type}' is not available.")
            return
        selected_hardware = hardware_type
        print(f"Using provided hardware type: {selected_hardware}")
    else:
        # Display hardware options to the user
        print("Available hardware types:")
        for i, hardware in enumerate(hardware_types, start=1):
            print(f"{i}. {hardware}")

        # Let the user choose a hardware type
        choice = None
        while choice is None:
            try:
                choice = int(input("Select a hardware type by entering the corresponding number: "))
                if choice < 1 or choice > len(hardware_types):
                    print("Invalid choice. Please try again.")
                    choice = None
            except ValueError:
                print("Invalid input. Please enter a number.")

        selected_hardware = hardware_types[choice - 1]
        print(f"You selected: {selected_hardware}")

    # Define the remote paths for the required files
    remote_files = {
        "base_image.qcow2": f"{CURATED_IMAGES_FOLDER}{selected_hardware}/start/base_image.qcow2",
        "OVMF": f"{CURATED_IMAGES_FOLDER}{selected_hardware}/start/OVMF",
        "initramfs.cpio.gz": f"{CURATED_IMAGES_FOLDER}{selected_hardware}/start/initramfs.cpio.gz",
        "vmlinuz-6.9.0-snp-guest-a38297e3fb01": f"{CURATED_IMAGES_FOLDER}{selected_hardware}/start/vmlinuz-6.9.0-snp-guest-a38297e3fb01",
    }

    # Define the local download directory
    local_download_dir = Path(f"{CONF_FOLDER}/{step_name}/image/{selected_hardware}").resolve()
    os.makedirs(local_download_dir, exist_ok=True)

    # SSH configuration
    ssh_config_path = CURATED_IMAGES_CONFIG_FILE
    host_alias = CURATED_IMAGES_HOST_ALIAS

    # Download the files from the remote machine
    try:
        print(f"Connecting to {host_alias} to download the required files...")
        client = connect_with_jump_chain(ssh_config_path, host_alias)
        sftp = client.open_sftp()

        for file_name, remote_path in remote_files.items():
            local_path = local_download_dir / file_name
            print(f"Downloading {remote_path} to {local_path}...")
            sftp.get(remote_path, str(local_path))
            print(f"{file_name} downloaded successfully to {local_path}")

        sftp.close()
        client.close()
        print("All files downloaded successfully.")
    except Exception as e:
        print(f"Error downloading files: {e}")