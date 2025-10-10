import os
from pathlib import Path
# from simplicitee.utils.configuration_file import ConfigurationFile
from simplicitee.utils.ssh import connect_with_jump_chain

from simplicitee import SIMPLICITEE_STEPS_FOLDER, IMAGE_FOLDER, CURATED_IMAGES_CONFIG_FILE, CURATED_IMAGES_HOST_ALIAS, CURATED_IMAGES_FOLDER

def fetch_base_image(step_name):
    """
    Fetch base image information based on the hardware type selected by the user.

    Args:
        step_name (str): The step name used to identify the configuration file in CONF_FOLDER.

    The function:
        1. Loads the configuration file for the given step name.
        2. Retrieves the hardware type from the configuration.
        3. Downloads the required files (base image, OVMF, initramfs, and kernel) from a remote server using SFTP.
        4. Saves the downloaded files in a local directory named after the step name.

    Returns:
        None: If no hardware type is available in the configuration file.
    """
    # Load the configuration file
    config_file_path = os.path.join(CONF_FOLDER, step_name, "conf.toml")
    config = ConfigurationFile(config_file_path)
    hardware_type = config.get_hardware_type()

    if not hardware_type:
        print("No hardware types available in the configuration file. Maybe you need to run 'stee fetch-available-configuration' first.")
        return

    # Define the remote paths for the required files
    remote_files = {
        "base_image.qcow2": f"{CURATED_IMAGES_FOLDER}{hardware_type}/base_image.qcow2",
        "OVMF": f"{CURATED_IMAGES_FOLDER}{hardware_type}/OVMF",
        "initramfs.cpio.gz": f"{CURATED_IMAGES_FOLDER}{hardware_type}/initramfs.cpio.gz",
        "vmlinuz-6.9.0-snp-guest-a38297e3fb01": f"{CURATED_IMAGES_FOLDER}{hardware_type}/vmlinuz-6.9.0-snp-guest-a38297e3fb01",
    }

    # Define the local download directory
    local_download_dir = Path(f"{CONF_FOLDER}/{step_name}/{IMAGE_FOLDER}").resolve()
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

    # Update the configuration file with the downloaded paths
    print("Updating configuration file of the step with downloaded file paths...")
    config.data["vm"]["ovmf_file"] = f"{local_download_dir}/OVMF"
    config.data["vm"]["initrd_file"] = f"{local_download_dir}/initramfs.cpio.gz"
    config.data["vm"]["kernel_file"] = f"{local_download_dir}/vmlinuz-6.9.0-snp-guest-a38297e3fb01"
    config._write()