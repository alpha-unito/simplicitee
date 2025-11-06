import click
import sys
import asyncio
from simplicitee.commands.design.init import init as init_command
from simplicitee.commands.design.prepare_image import prepare_image as prepare_image_command
from simplicitee.commands.design.encrypt_image import encrypt_image as encrypt_image_command
from simplicitee.commands.design.prepare_data import prepare_data as prepare_data_command
from simplicitee.commands.design.move import move as move_command
from simplicitee.commands.design.clean import clean as clean_command
from simplicitee.commands.runtime.start import deploy_vm as deploy_vm_command
from simplicitee.commands.runtime.stop import teardown_vm as teardown_vm_command
from simplicitee.commands.runtime.exec import execute_on_vm as execute_on_vm_command
from simplicitee.commands.runtime.inspect import inspect_vm as inspect_vm_command
# from simplicitee.commands.fetch_available_configuration import fetch_available_configuration as fetch_available_configuration_command
# from simplicitee.commands.fetch_base_image import fetch_base_image as fetch_base_image_command
# from simplicitee.commands.stop import test_command as test_command_cmd
# from simplicitee.commands.benchmark.boot import benchmark_vm as benchmark_vm_command
# from simplicitee.commands.benchmark.boot import benchmark_non_confidential_vm as benchmark_non_confidential_vm_command
# from simplicitee.commands.benchmark.boot import deploy_non_confidential_vm_test as deploy_non_confidential_vm_test_command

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
@click.option('--step_name', required=True, help="Step name.")
@click.option('--data_file', required=True, type=click.Path(exists=True), help="Path to TOML file containing list of files to encrypt.")
def prepare_data(step_name, data_file):
    """
    Encrypt files and folders in a LUKS2-encrypted qcow2 image.
    """
    prepare_data_command(step_name, data_file=data_file)

@stee.command()
@click.option('--step_name', required=True, help="Step name.")
@click.option('--integrity', default=False, is_flag=True, help="Enable LUKS integrity protection.")
def encrypt_image(step_name, integrity=False):
    """
    Encrypt a VM image.
    """
    encrypt_image_command(step_name, integrity=integrity)

@stee.command()
@click.option('--step_name', required=True, help="Step name.")
@click.option('--local', default=False, is_flag=True, help="Whether to clean the local step folder.")
@click.option('--remote', default=True, is_flag=True, help="Whether to clean the remote step folder.")
def clean(step_name, local=False, remote=True):
    """
    Clean up a VM image.
    """
    asyncio.run(clean_command(step_name, local=local, remote=remote))

@stee.command()
@click.option('--step_name', required=True, help="Step name.")
@click.option('--copy_tool', default="scp", help="Tool to use for copying files. Can be 'scp' or 'rsync'. Default is 'scp'.")
@click.option('--plain_image', default=False, is_flag=True, help="Whether to move the plain image.")
@click.option('--enc_image', default=True, is_flag=True, help="Whether to move the encrypted image and associated files.")
def move(step_name, copy_tool="scp", plain_image=False, enc_image=True):
    """
    Move the VM image on the remote machine.
    """
    asyncio.run(move_command(step_name, copy_tool=copy_tool, plain_image=plain_image, enc_image=enc_image))

@stee.command(name='start')
@click.argument('step_name', required=True)
@click.option('--vcpu', required=True, type=int, help="Number of vCPUs to allocate for the VM.")
@click.option('--memory', required=True, type=int, help="Amount of memory to allocate for the VM in bytes.")
@click.option('--ip_address', required=True, help="Static IP address to assign to the VM.")
@click.option('--mac_address', required=True, help="MAC address to assign to the VM.")
@click.option('--fde', default=True, is_flag=True, help="Whether the image is encrypted.")
@click.option('--check_existing', default=True, is_flag=True, help="Whether to check for existing files.")
def deploy_vm(step_name, vcpu, memory, ip_address, mac_address, fde=True, check_existing=True):
    """
    Deploy a VM image.
    """
    asyncio.run(deploy_vm_command(step_name, vcpu, memory, ip_address, mac_address, fde=fde, check_existing=check_existing))

@stee.command(name='stop')
@click.argument('step_name', required=True)
@click.option('--force', default=False, is_flag=True, help="Force power off by killing by PID if graceful shutdown fails.")
def teardown_vm(step_name, force=False):
    """
    Execute a command on the VM.
    """
    asyncio.run(teardown_vm_command(step_name, force=force))

@stee.command(name="exec")
@click.option('--test', default=True, is_flag=True, help="Run in test mode.")
@click.option('--quiet', default=False, is_flag=True, help="Run in quiet mode.")
@click.option('--stdin', default=False, is_flag=True, help="Run with stdin enabled on PIPE")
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

# @test.command(name='start')
# @click.argument('step_name', required=True)
# def deploy_non_confidential_vm(step_name):
#     """
#     Deploy a non-confidential VM image.
#     """
#     asyncio.run(deploy_non_confidential_vm_test_command(step_name))

if __name__ == '__main__':
    stee()