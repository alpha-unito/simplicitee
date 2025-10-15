import click
import sys
import asyncio
from simplicitee.commands.design.init import init as init_command
from simplicitee.commands.fetch_available_configuration import fetch_available_configuration as fetch_available_configuration_command
from simplicitee.commands.fetch_base_image import fetch_base_image as fetch_base_image_command
from simplicitee.commands.design.prepare_image import prepare_image as prepare_image_command
from simplicitee.commands.encrypt_vm import encrypt_vm as encrypt_vm_command
from simplicitee.commands.design.move_vm import move_vm as move_vm_command
from simplicitee.commands.runtime.start import deploy_vm as deploy_vm_command
from simplicitee.commands.stop import teardown_vm as teardown_vm_command
from simplicitee.commands.stop import execute_on_vm as execute_on_vm_command
from simplicitee.commands.stop import test_command as test_command_cmd
# from simplicitee.commands.benchmark.boot import benchmark_vm as benchmark_vm_command
# from simplicitee.commands.benchmark.boot import benchmark_non_confidential_vm as benchmark_non_confidential_vm_command
# from simplicitee.commands.benchmark.boot import deploy_non_confidential_vm_test as deploy_non_confidential_vm_test_command
from simplicitee.commands.inspect import inspect_vm as inspect_vm_command

@click.group()
def stee():
    pass

@click.group()
def test():
    """Test-related commands."""
    pass

stee.add_command(test)

@stee.command()
@click.option('--ssh_config_path', required=True, type=click.Path(exists=True), help="Path to the SSH config file.")
@click.option('--host_name', required=True, help="Hostname in the config file.")
@click.option('--home_folder', required=True, help="Home folder for the SSH connection.")
@click.option('--hardware_type', required=True, help="Hardware type.")
@click.option('--hypervisor', default="/usr/local/bin/qemu-system-x86_64", help="Path to the hypervisor (qemu-system-x86_64).")
@click.option('--step_name', default="", help="Optional step name.")
@click.option('--cpu_family', default=None, help="CPU family (for SNP hardware type).")
def init(ssh_config_path, host_name, home_folder, hardware_type, hypervisor, step_name, cpu_family):
    """
    Initialize the step configuration file.
    """
    hardware_opts = {}
    if hardware_type == "snp" and cpu_family:
        hardware_opts["cpu_family"] = cpu_family
    init_command(ssh_config_path, host_name, home_folder, hardware_type, hypervisor, step_name, hardware_opts=hardware_opts)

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
@click.option('--ncpu', required=True, type=int, help="Number of CPUs to allocate for the VM.")
@click.option('--memory', required=True, type=int, help="Amount of memory to allocate for the VM in bytes.")
@click.option('--hostname', required=True, help="Hostname to set in the VM.")
@click.option('--username', required=True, help="Username to set in the VM.")
@click.option('--ssh_key', required=True, multiple=True, type=click.Path(exists=True), help="Public SSH key path(s) to access the VM. Can be provided multiple times.")
@click.option('--password', default=None, help="Password for the VM.")
def prepare_image(step_name, ncpu, memory, hostname, username, ssh_key, password=None):
    """
    Prepare a cloud-init image.
    """
    # `ssh_key` will be a tuple when multiple=True; pass through to the command handler
    prepare_image_command(step_name, ncpu=ncpu, memory=memory, hostname=hostname, username=username, ssh_key=ssh_key, password=password)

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
@click.option('--copy_tool', default="scp", help="Tool to use for copying files. Can be 'scp' or 'rsync'. Default is 'scp'.")
def move_vm(step_name, copy_tool="scp"):
    """
    Move the VM image on the remote machine.
    """
    asyncio.run(move_vm_command(step_name, copy_tool=copy_tool))

@stee.command(name='start')
@click.argument('step_name', required=True)
@click.option('--vcpu', required=True, type=int, help="Number of vCPUs to allocate for the VM.")
@click.option('--memory', required=True, type=int, help="Amount of memory to allocate for the VM in bytes.")
@click.option('--hypervisor', required=True, help="Hypervisor path to use for running the VM. (path to qemu-system in the CSP)")
@click.option('--ip_address', required=True, help="Static IP address to assign to the VM.")
@click.option('--mac_address', required=True, help="MAC address to assign to the VM.")
def deploy_vm(step_name, vcpu, memory, hypervisor, ip_address, mac_address):
    """
    Deploy a VM image.
    """
    asyncio.run(deploy_vm_command(step_name, vcpu, memory, hypervisor, ip_address, mac_address))

@stee.command(name='stop')
@click.argument('step_name', required=True)
def teardown_vm(step_name):
    """
    Execute a command on the VM.
    """
    asyncio.run(teardown_vm_command(step_name))

@stee.command()
@click.option('--step_name', required=True, help="Step name.")
def test_command(step_name):
    """
    Execute a command on the VM.
    """
    asyncio.run(test_command_cmd(step_name))


@stee.command(name="exec")
@click.option('--test', is_flag=True, help="Run in test mode.")
@click.option('--quiet', is_flag=True, help="Run in quiet mode.")
@click.option('--stdin', is_flag=True, help="Run with stdin enabled on PIPE")
@click.argument('step_name', required=True)
@click.argument('command', nargs=-1, required=True)
def execute_on_vm(step_name, command, test=False, quiet=False, stdin=False):
    """
    Execute a command on the VM.

    Example:
        stee exec STEP_NAME -- ls -l /etc
    """
    sys.exit(asyncio.run(execute_on_vm_command(step_name, command, test=test, quiet=quiet, stdin=stdin)))

@stee.command(name="inspect")
@click.argument('step_name', required=True)
def inspect_vm(step_name):
    """
    Inspect the VM and return its configuration.
    """
    vm_info = asyncio.run(inspect_vm_command(step_name))
    print(vm_info)
    return vm_info

# @test.command()
# @click.option('--step_name', required=True, help="Step name.")
# @click.option('--luks_password', required=True, help="LUKS password for encryption.")
# @click.option('--iterations', default=10, help="Number of iterations for benchmarking.")
# def benchmark_vm(step_name, luks_password, iterations=10):
#     """
#     Deploy a VM image and take startup time.
#     """
#     benchmark_vm_command(step_name, luks_password, iterations=iterations)

# @test.command()
# @click.option('--step_name', required=True, help="Step name.")
# @click.option('--iterations', default=10, help="Number of iterations for benchmarking.")
# def benchmark_non_confidential_vm(step_name, iterations=10):
#     """
#     Deploy a non-confidential VM image and take startup time.
#     """
#     benchmark_non_confidential_vm_command(step_name, iterations=iterations)

@test.command(name='start')
@click.argument('step_name', required=True)
def deploy_non_confidential_vm(step_name):
    """
    Deploy a non-confidential VM image.
    """
    asyncio.run(deploy_non_confidential_vm_test_command(step_name))

if __name__ == '__main__':
    stee()