import os
import subprocess
from stee.utils.configuration_file import ConfigurationFile
from stee import CONF_FOLDER

def execute_on_vm(step_name, command, test=False):
    """
    Execute a shell command on the remote VM over SSH.

    Args:
        step_name (str): The step name used to identify the configuration folder in CONF_FOLDER.
        command (str): The shell command to execute on the remote VM.
    """
    # Load configuration
    conf_file_path = os.path.join(CONF_FOLDER, step_name, "conf.toml")
    config = ConfigurationFile(conf_file_path)
    ssh_config = config.get_ssh_config()
    network_config = config.data.get("launch", {}).get("network", {})

    ssh_config_path = ssh_config.get("path")
    jump_host = ssh_config.get("host")
    vm_ip = network_config.get("ip_address")

    if not ssh_config_path or not jump_host or not vm_ip:
        print("SSH or network configuration is incomplete. Ensure 'path', 'host', and 'ip_address' are set in the TOML file.")
        return

    # if test is true add -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null to the ssh command
    if test:
        ssh_command = [
            "ssh",
            "-F", ssh_config_path,
            "-J", jump_host,
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            f"ubuntu@{vm_ip}",
            command
        ]
    else:
        ssh_command = [
            "ssh",
            "-F", ssh_config_path,
            "-J", jump_host,
            f"ubuntu@{vm_ip}",
            command
        ]

    try:
        print(f"Executing command on VM: {' '.join(ssh_command)}")
        subprocess.run(ssh_command, check=True)
    except subprocess.CalledProcessError as e:
        # Only print error for non-shutdown commands
        if command.startswith("sudo shutdown") and e.returncode == 255:
            print("VM has been shut down successfully.")
            return True
        else:
            print(f"Error executing command on VM: {e}")
            return False
    return True

def teardown_vm(step_name):
    return execute_on_vm(step_name, "sudo shutdown -h now", test=True)