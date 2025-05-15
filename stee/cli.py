import click
from stee.commands.init import init as init_command
from stee.commands.fetch_hardware import fetch_hardware as fetch_hardware_command
from stee.commands.fetch_base_image import fetch_base_image as fetch_base_image_command
from stee.commands.prepare_image import prepare_image as prepare_image_command
from stee.commands.encrypt_vm import encrypt_vm as encrypt_vm_command
from stee.commands.deploy_vm import deploy_vm as deploy_vm_command

@click.group()
def stee():
    pass

@stee.command()
@click.option('--ssh_config_path', required=True, type=click.Path(exists=True), help="Path to the SSH config file.")
@click.option('--host_name', required=True, help="Host name.")
@click.option('--step_name', default="", help="Optional step name.")
def init(ssh_config_path, host_name, step_name):
    """
    Initialize the step configuration.
    """
    # Call the init function from init.py
    init_command(ssh_config_path, host_name, step_name)

@stee.command()
@click.option('--step_name', required=True, help="Step name.")
def fetch_hardware(step_name):
    """
    Fetch hardware information.
    """
    # Call the fetch_hardware function from fetch_hardware.py
    fetch_hardware_command(step_name)


@stee.command()
@click.option('--step_name', required=True, help="Step name.")
@click.option("--hardware_type", default=None, help="Specify the hardware type directly to skip user prompt.")
def fetch_base_image(step_name, hardware_type=None):
    """
    Fetch base image and OVMF for hardware specified on step_name.
    """
    # Call the fetch_base_image function from fetch_base_image.py
    fetch_base_image_command(step_name, hardware_type)

@stee.command()
@click.option('--step_name', required=True, help="Step name.")
def prepare_image(step_name):
    """
    Prepare a cloud-init image.
    """
    prepare_image_command(step_name)

@stee.command()
@click.option('--step_name', required=True, help="Step name.")
@click.option('--luks_password', required=True, help="LUKS password for encryption.")
@click.option('--output_image', default=None, help="Output image name.")
def encrypt_vm(step_name, luks_password, output_image=None):
    """
    Encrypt a VM image.
    """
    encrypt_vm_command(step_name, luks_password, output_image)


@stee.command()
@click.option('--ssh_config_path', required=True, type=click.Path(exists=True), help="Path to the SSH config file.")
@click.option('--host_name', required=True, help="Host name.")
@click.option('--step_name', required=True, help="Step name.")
@click.option('--hardware_type', default=None, help="Specify the hardware type directly to skip user prompt.")
def prepare_new(ssh_config_path, host_name, step_name, hardware_type):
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
    timestamp =init_command(ssh_config_path, host_name, step_name)

    # Step 2: Fetch hardware information
    print("Running fetch-hardware command...")
    fetch_hardware_command(timestamp + step_name)

    # Step 3: Fetch base image
    print("Running fetch-base-image command...")
    fetch_base_image_command(timestamp + step_name, hardware_type)



@stee.command()
@click.option('--step_name', required=True, help="Step name.")
@click.option('--luks_password', required=True, help="LUKS password for encryption.")
def deploy_vm(step_name, luks_password):
    """
    Encrypt a VM image.
    """
    deploy_vm_command(step_name, luks_password)


if __name__ == '__main__':
    stee()