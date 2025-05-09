import click
from stee.commands.init import init as init_command
from stee.commands.fetch_hardware import fetch_hardware as fetch_hardware_command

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

if __name__ == '__main__':
    stee()