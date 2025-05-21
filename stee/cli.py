import click
from stee.commands.init import init as init_command
from stee.commands.fetch_available_configuration import fetch_available_configuration as fetch_available_configuration_command
from stee.commands.fetch_base_image import fetch_base_image as fetch_base_image_command
from stee.commands.prepare_image import prepare_image as prepare_image_command
from stee.commands.encrypt_vm import encrypt_vm as encrypt_vm_command
from stee.commands.move_vm import move_vm as move_vm_command
from stee.commands.deploy_vm import deploy_vm as deploy_vm_command
from stee.commands.teardown_vm import teardown_vm as teardown_vm_command
from stee.commands.teardown_vm import execute_on_vm as execute_on_vm_command

@click.group()
def stee():
    pass

@stee.command()
@click.option('--ssh_config_path', required=True, type=click.Path(exists=True), help="Path to the SSH config file.")
@click.option('--host_name', required=True, help="Hostname in the config file.")
@click.option('--home_folder', required=True, help="Home folder for the SSH connection.")
@click.option('--suffix_step_name', default="", help="Optional step suffix name.")
def init(ssh_config_path, host_name, home_folder, suffix_step_name):
    """
    Initialize the step configuration file.
    """
    init_command(ssh_config_path, host_name, home_folder, suffix_step_name)

@stee.command()
@click.option('--step_name', required=True, help="Step name.")
@click.option('--default', is_flag=True, help="Use default configuration without user prompt.")
def fetch_available_configuration(step_name, default=False):
    """
    Fetch available configuration information.
    """
    fetch_available_configuration_command(step_name, default=default)


@stee.command()
@click.option('--step_name', required=True, help="Step name.")
def fetch_base_image(step_name):
    """
    Fetch base image, kernel, initramfs and OVMF for the hardware specified in step_name.
    """
    # Call the fetch_base_image function from fetch_base_image.py
    fetch_base_image_command(step_name)

@stee.command()
@click.option('--step_name', required=True, help="Step name.")
@click.option('--ncpu', default="", help="Number of CPUs to allocate for the VM.")
@click.option('--memory', default="4096", help="Amount of memory to allocate for the VM in MB.")
def prepare_image(step_name, ncpu="", memory="4096"):
    """
    Prepare a cloud-init image.
    """
    prepare_image_command(step_name, ncpu=ncpu, memory=memory)

@stee.command()
@click.option('--ssh_config_path', required=True, type=click.Path(exists=True), help="Path to the SSH config file.")
@click.option('--host_name', required=True, help="Host name.")
@click.option('--home_folder', required=True, help="Home folder for the SSH connection.")
@click.option('--suffix_step_name', default="", help="Optional step suffix name.")
def design_vm(ssh_config_path, host_name, home_folder, suffix_step_name):
    """
    Run all commands sequentially: init, fetch-hardware, and fetch-base-image.

    Args:
        ssh_config_path: Path to the SSH configuration file.
        host_name: Host name for the SSH connection.
        step_name: Step name used for configuration and hardware fetching.
        hardware_type: Optional hardware type to skip user prompt in fetch-base-image.
    """
    # Step 1: Initialize the configuration
    print("Running init command...")
    timestamp = init_command(ssh_config_path, host_name, home_folder, suffix_step_name)
    if not timestamp:
        print("Initialization failed. Exiting.")
        return
    step_name = timestamp + suffix_step_name

    # Step 2: Fetch available configuration
    print("Running fetch-available-configuration command...")
    fetch_available_configuration_command(step_name, default=True)

    # Step 3: Fetch base image
    print("Running fetch-base-image command...")
    fetch_base_image_command(step_name)

@stee.command()
@click.option('--step_name', required=True, help="Step name.")
@click.option('--luks_password', required=True, help="LUKS password for encryption.")
def encrypt_vm(step_name, luks_password):
    """
    Encrypt a VM image.
    """
    encrypt_vm_command(step_name, luks_password)

@stee.command()
@click.option('--step_name', required=True, help="Step name.")
def move_vm(step_name):
    """
    Move the VM image on the remote machine.
    """
    move_vm_command(step_name)

@stee.command()
@click.option('--step_name', required=True, help="Step name.")
@click.option('--luks_password', required=True, help="LUKS password for encryption.")
def deploy_vm(step_name, luks_password):
    """
    Deploy a VM image.
    """
    deploy_vm_command(step_name, luks_password)

@stee.command()
@click.option('--step_name', required=True, help="Step name.")
def teardown_vm(step_name):
    """
    Execute a command on the VM.
    """
    teardown_vm_command(step_name)

@stee.command()
@click.option('--step_name', required=True, help="Step name.")
@click.option('--command', required=True, help="Command to execute on the VM.")
def execute_on_vm(step_name, command):
    """
    Execute a command on the VM.
    """
    execute_on_vm_command(step_name, command)

if __name__ == '__main__':
    stee()