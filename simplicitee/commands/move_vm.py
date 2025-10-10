import os
# from simplicitee.utils.configuration_file import ConfigurationFile
from simplicitee.utils.ssh import connect_with_jump_chain
from simplicitee import SIMPLICITEE_STEPS_FOLDER, IMAGE_FOLDER

def move_vm(step_name, non_confidential=False):
    # Define paths to the required files
    step_folder = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name)
    image_folder = os.path.join(step_folder, IMAGE_FOLDER)
    conf_file_path = os.path.join(step_folder, "conf.toml")

    # Load the configuration file
    config = ConfigurationFile(conf_file_path)
    ssh_config = config.get_ssh_config()

    # Extract SSH configuration details
    ssh_config_path = ssh_config.get("path")
    host_name = ssh_config.get("host")
    remote_home = ssh_config.get("home")

    if not ssh_config_path or not host_name or not remote_home:
        raise ValueError("SSH configuration is incomplete. Ensure 'path', 'host', and 'home' are set in the TOML file.")

    try:
        print(f"Connecting to remote host {host_name}...")
        client = connect_with_jump_chain(ssh_config_path, host_name)
        sftp = client.open_sftp()

        # Check if the remote folder exists before trying to create it
        remote_folder = os.path.join(remote_home, step_name)
        folders = sftp.listdir(os.path.dirname(remote_folder))
        if os.path.basename(remote_folder) not in folders:
            sftp.mkdir(remote_folder)

        # Copy image files to the remote machine
        ovmf_file = config.data["vm"]["ovmf_file"]
        initrd_file = config.data["vm"]["initrd_file"]
        kernel_file = config.data["vm"]["kernel_file"]
        image_path = os.path.join(image_folder, "encrypted.qcow2")
        non_confidential_image_path = os.path.join(image_folder, "base_image.qcow2")
        
        if non_confidential:
            files_to_copy = {
                "base_image.qcow2": non_confidential_image_path,
                "vmlinuz-6.9.0-snp-guest-a38297e3fb01": kernel_file,
                "initramfs.cpio.gz": initrd_file,
                "OVMF2": ovmf_file,
            }
        else:
            files_to_copy = {
                "encrypted.qcow2": image_path,
                "vmlinuz-6.9.0-snp-guest-a38297e3fb01": kernel_file,
                "initramfs.cpio.gz": initrd_file,
                "OVMF": ovmf_file,
            }
            
        for file_name, local_path in files_to_copy.items():
            if not os.path.exists(local_path):
                print(f"Required file not found: {local_path}")
                return
            remote_path = os.path.join(remote_folder, file_name)
            print(f"Copying {local_path} to {remote_path}...")
            sftp.put(local_path, remote_path)
        print("All files successfully copied to the remote machine.")

    except Exception as e:
        print(f"Error during deployment: {e}")
    finally:
        if 'sftp' in locals():
            sftp.close()
        if 'client' in locals():
            client.close()