import asyncio
import subprocess
import sys

import click

from simplicitee import STEE_SUPPORTED_TEE_TYPES
from simplicitee.commands.design.clean import clean as clean_command
from simplicitee.commands.design.encrypt_image import (
    encrypt_image as encrypt_image_command,
)
from simplicitee.commands.design.init import init as init_command
from simplicitee.commands.design.move import move as move_command
from simplicitee.commands.design.prepare_data import (
    prepare_data as prepare_data_command,
)
from simplicitee.commands.design.prepare_image import (
    prepare_image as prepare_image_command,
)
from simplicitee.commands.design.replicate import replicate as replicate_command
from simplicitee.commands.runtime.attach import attach as attach_command
from simplicitee.commands.runtime.copy import copy as copy_command
from simplicitee.commands.runtime.exec import execute_on_vm as execute_on_vm_command
from simplicitee.commands.runtime.inspect import (
    VMInfo,
)
from simplicitee.commands.runtime.inspect import (
    inspect_vm as inspect_vm_command,
)
from simplicitee.commands.runtime.start import deploy_vm as deploy_vm_command
from simplicitee.commands.runtime.status import status as status_command
from simplicitee.commands.runtime.stop import teardown_vm as teardown_vm_command
from simplicitee.commands.setup.attestation import build as attestation_build
from simplicitee.commands.setup.attestation import clean as attestation_clean
from simplicitee.commands.setup.attestation import start as attestation_start
from simplicitee.commands.setup.attestation import status as attestation_status
from simplicitee.commands.setup.attestation import stop as attestation_stop
from simplicitee.commands.setup.image import clean_base as image_clean
from simplicitee.commands.setup.image import fetch as image_fetch
from simplicitee.commands.setup.image import grow as image_grow
from simplicitee.commands.setup.image import shrink as image_shrink
from simplicitee.commands.setup.init import init as setup_init
from simplicitee.commands.setup.init import uninstall as setup_uninstall
from simplicitee.commands.setup.tee import bake as tee_bake
from simplicitee.commands.setup.tee import build_boot as tee_build_boot
from simplicitee.commands.setup.tee import clean as tee_clean
from simplicitee.utils.configuration_file import HardwareType
from simplicitee.utils.exception import SimpliciTEEError


class SimpliciTEECLI(click.Group):
    """Click group that converts operation errors into clean Click exceptions."""

    def invoke(self, ctx: click.Context) -> object:
        try:
            return super().invoke(ctx)
        except SimpliciTEEError as e:
            raise click.ClickException(str(e)) from e


def parse_key_value(
    ctx: click.Context, param: click.Parameter, values: tuple[str, ...]
) -> dict[str, str]:
    """Convert multiple --extra key=value into a dict."""
    extra: dict[str, str] = {}
    for item in values:
        if "=" not in item:
            raise click.BadParameter(f"Expected KEY=VALUE, got: {item}")
        key, value = item.split("=", 1)
        extra[key] = value
    return extra


@click.group(cls=SimpliciTEECLI)
def stee() -> None:
    pass


# ---------------------------------------------------------------------------
# Setup phase: init / uninstall
# ---------------------------------------------------------------------------


@stee.command(name="init")
def init() -> None:
    """Initialize the SimpliciTEE home directory layout."""
    setup_init()


@stee.command(name="uninstall")
def uninstall() -> None:
    """Uninstall SimpliciTEE and remove all configurations and images."""
    try:
        setup_uninstall()
    except (subprocess.CalledProcessError, PermissionError, OSError) as e:
        raise click.ClickException(
            f"{e}\n"
            "Removing all configurations and images may require root "
            "privileges if any artifacts were built with sudo. "
            "Re-run it with: `sudo stee uninstall`"
        )


# ---------------------------------------------------------------------------
# Setup phase: attestation
# ---------------------------------------------------------------------------


@stee.group()
def attestation() -> None:
    """Build, run and clean the attestation infrastructure."""


@attestation.command(name="build")
@click.option(
    "--host_ip", required=True, help="Host IP where attestation services run."
)
def attestation_build_cmd(host_ip: str) -> None:
    """Build the Trustee attestation components and kbs-client."""
    try:
        attestation_build(host_ip)
    except (subprocess.CalledProcessError, PermissionError, OSError) as e:
        raise click.ClickException(
            f"{e}\n"
            "This command requires root privileges. "
            f"Re-run it with: `sudo stee attestation build --host_ip {host_ip}`"
        )


@attestation.command(name="start")
def attestation_start_cmd() -> None:
    """Start the Trustee components (KBS, AS and RVPS)."""
    attestation_start()


@attestation.command(name="stop")
def attestation_stop_cmd() -> None:
    """Stop the Trustee components (KBS, AS and RVPS)."""
    attestation_stop()


@attestation.command(name="status")
def attestation_status_cmd() -> None:
    """Show the status of the Trustee components (KBS, AS and RVPS)."""
    attestation_status()


@attestation.command(name="clean")
def attestation_clean_cmd() -> None:
    """Stop and remove the Trustee components (KBS, AS and RVPS)."""
    try:
        attestation_clean()
    except (subprocess.CalledProcessError, PermissionError, OSError) as e:
        raise click.ClickException(
            f"{e}\n"
            "This command requires root privileges to remove root-owned "
            "artifacts. Re-run it with: `sudo stee attestation clean`"
        )


# ---------------------------------------------------------------------------
# Setup phase: image
# ---------------------------------------------------------------------------


@stee.group()
def image() -> None:
    """Build the base Ubuntu and TEE-capable images."""


@image.command(name="fetch")
@click.option("--url", default=None, help="Override the cloud image download URL.")
def image_fetch_cmd(url: str | None) -> None:
    """Download the base cloud image."""
    image_fetch(url)


@image.command(name="grow")
@click.option("--size_gb", default=None, type=int, help="Final image size in GB.")
def image_grow_cmd(size_gb: int | None) -> None:
    """Resize the base cloud image and grow its root partition."""
    try:
        image_grow(size_gb)
    except (subprocess.CalledProcessError, PermissionError, OSError) as e:
        flags = f" --size_gb {size_gb}" if size_gb else ""
        raise click.ClickException(
            f"{e}\n"
            "This command requires root privileges. "
            f"Re-run it with: `sudo stee image grow{flags}`"
        )


@image.command(name="clean")
@click.option(
    "--tee",
    default=None,
    type=click.Choice(STEE_SUPPORTED_TEE_TYPES),
    help="TEE to clean; omit to clean the base image.",
)
def image_clean_cmd(tee: str | None) -> None:
    """Clean the base cloud image or a TEE-specific image."""
    if tee is None:
        image_clean()
    else:
        try:
            tee_clean(tee)
        except (subprocess.CalledProcessError, PermissionError, OSError) as e:
            raise click.ClickException(
                f"{e}\n"
                "Removing TEE-specific components may require root privileges "
                "if they were built with sudo. "
                f"Re-run it with: `sudo stee image clean --tee {tee}`"
            )


@image.command(name="bake")
@click.option(
    "--tee",
    required=True,
    type=click.Choice(STEE_SUPPORTED_TEE_TYPES),
    help="Target TEE to bake.",
)
def image_bake_cmd(tee: str) -> None:
    """Bake the cloud image for a target TEE."""
    try:
        tee_bake(tee)
    except (subprocess.CalledProcessError, PermissionError, OSError) as e:
        raise click.ClickException(
            f"{e}\n"
            "This command requires root privileges. "
            f"Re-run it with: `sudo stee image bake --tee {tee}`"
        )


@image.command(name="shrink")
@click.option(
    "--tee",
    required=True,
    type=click.Choice(STEE_SUPPORTED_TEE_TYPES),
    help="Target TEE to shrink.",
)
def image_shrink_cmd(tee: str) -> None:
    """Shrink the baked image for a target TEE."""
    try:
        image_shrink(tee)
    except (subprocess.CalledProcessError, PermissionError, OSError) as e:
        raise click.ClickException(
            f"{e}\n"
            "This command requires root privileges. "
            f"Re-run it with: `sudo stee image shrink --tee {tee}`"
        )


@image.command(name="build_boot")
@click.option(
    "--tee",
    required=True,
    type=click.Choice(STEE_SUPPORTED_TEE_TYPES),
    help="Target TEE to build boot components for.",
)
def image_build_boot_cmd(tee: str) -> None:
    """Build the boot components (OVMF and measurement tool) for a TEE."""
    try:
        tee_build_boot(tee)
    except (subprocess.CalledProcessError, PermissionError, OSError) as e:
        raise click.ClickException(
            f"{e}\n"
            "This command requires root privileges. "
            f"Re-run it with: `sudo stee image build_boot --tee {tee}`"
        )


# ---------------------------------------------------------------------------
# Design + runtime phases: stee step
# ---------------------------------------------------------------------------


@stee.group()
def step() -> None:
    """Prepare and manage a step (design + runtime phases)."""


@step.command(name="init")
@click.argument("step_name", required=False)
@click.option(
    "--ssh_config_path",
    required=True,
    type=click.Path(exists=True),
    help="Path to the SSH config file.",
)
@click.option("--host_name", required=True, help="Hostname in the config file.")
@click.option(
    "--home_folder", required=True, help="Home folder for the SSH connection."
)
@click.option("--hardware_type", required=True, help="Hardware type.")
@click.option(
    "--hypervisor",
    default="/usr/bin/qemu-system-x86_64",
    help="Path to the hypervisor (qemu-system-x86_64).",
)
@click.option("--cpu_family", default=None, help="CPU family (for SNP hardware type).")
def step_init(
    step_name: str | None,
    ssh_config_path: str,
    host_name: str,
    home_folder: str,
    hardware_type: HardwareType,
    hypervisor: str = "/usr/bin/qemu-system-x86_64",
    cpu_family: str | None = None,
) -> None:
    """Initialize the step configuration file."""
    hardware_opts: dict[str, str | int] = {}
    if hardware_type == "snp" and cpu_family:
        hardware_opts["cpu_family"] = cpu_family
    init_command(
        ssh_config_path,
        host_name,
        home_folder,
        hardware_type,
        hypervisor,
        step_name or "",
        hardware_opts=hardware_opts,
    )


@step.command(name="prepare-image")
@click.argument("step_name", required=True)
@click.option(
    "--ncpu", required=True, type=int, help="Number of CPUs to allocate for the VM."
)
@click.option(
    "--memory",
    required=True,
    type=int,
    help="Amount of memory to allocate for the VM in MB.",
)
@click.option("--hostname", required=True, help="Hostname to set in the VM.")
@click.option("--username", required=True, help="Username to set in the VM.")
@click.option(
    "--ssh_key",
    required=True,
    multiple=True,
    type=click.Path(exists=True),
    help="Public SSH key path(s) to access the VM. Can be provided multiple times.",
)
@click.option("--password", default=None, help="Password for the VM.")
@click.option(
    "--proceed_prompt",
    default=True,
    is_flag=True,
    help="Whether to prompt for confirmation before proceeding.",
)
def prepare_image(
    step_name: str,
    ncpu: int,
    memory: int,
    hostname: str,
    username: str,
    ssh_key: tuple[str, ...],
    password: str | None = None,
    proceed_prompt: bool = True,
) -> None:
    """Prepare a cloud-init image."""
    prepare_image_command(
        step_name,
        ncpu=ncpu,
        memory=memory,
        hostname=hostname,
        username=username,
        ssh_key=ssh_key,
        password=password,
        proceed_prompt=proceed_prompt,
    )


@step.command(name="prepare-data")
@click.argument("step_name", required=True)
@click.option(
    "--data_file",
    required=True,
    type=click.Path(exists=True),
    help="Path to TOML file containing list of files to encrypt.",
)
def prepare_data(step_name: str, data_file: str) -> None:
    """Prepare data files disks for inclusion in the VM. Disks can be encrypted."""
    try:
        prepare_data_command(step_name, data_file=data_file)
    except (subprocess.CalledProcessError, PermissionError, OSError) as e:
        raise click.ClickException(
            f"{e}\n"
            "This command requires root privileges. "
            f"Re-run it with: `sudo stee step prepare-data {step_name} "
            f"--data_file {data_file}`"
        )


@step.command(name="encrypt-image")
@click.argument("step_name", required=True)
@click.option(
    "--integrity", default=False, is_flag=True, help="Enable LUKS integrity protection."
)
def encrypt_image(step_name: str, integrity: bool = False) -> None:
    """Encrypt a VM image."""
    try:
        encrypt_image_command(step_name, integrity=integrity)
    except (subprocess.CalledProcessError, PermissionError, OSError) as e:
        flags = " --integrity" if integrity else ""
        raise click.ClickException(
            f"{e}\n"
            "This command requires root privileges. "
            f"Re-run it with: `sudo stee step encrypt-image {step_name}{flags}`"
        )


@step.command(name="clean")
@click.argument("step_name", required=True)
@click.option(
    "--local",
    default=False,
    is_flag=True,
    help="Whether to clean the local step folder.",
)
@click.option(
    "--remote",
    default=False,
    is_flag=True,
    help="Whether to clean the remote step folder.",
)
def clean(step_name: str, local: bool = False, remote: bool = False) -> None:
    """Clean up a VM image."""
    asyncio.run(clean_command(step_name, local=local, remote=remote))


@step.command(name="move")
@click.argument("step_name", required=True)
@click.option(
    "--copy_tool",
    default="scp",
    help="Tool to use for copying files. Can be 'scp' or 'rsync'. Default is 'scp'.",
)
@click.option(
    "--plain_image",
    default=False,
    is_flag=True,
    help="Whether to move the plain image.",
)
@click.option(
    "--enc_image",
    default=False,
    is_flag=True,
    help="Whether to move the encrypted image and associated files.",
)
@click.option(
    "--integ_image",
    default=False,
    is_flag=True,
    help="Whether to move the integrity-protected encrypted image and associated files.",
)
@click.option(
    "--disks", default=False, is_flag=True, help="Whether to move the data disks."
)
def move(
    step_name: str,
    copy_tool: str = "scp",
    plain_image: bool = False,
    enc_image: bool = False,
    integ_image: bool = False,
    disks: bool = False,
) -> None:
    """Move the VM image on the remote machine."""
    asyncio.run(
        move_command(
            step_name,
            copy_tool=copy_tool,
            plain_image=plain_image,
            enc_image=enc_image,
            integ_image=integ_image,
            disks=disks,
        )
    )


@step.command(name="replicate")
@click.argument("step_name", required=True)
@click.option(
    "--nreplicas", required=True, type=int, help="Number of replicas to create."
)
def replicate(step_name: str, nreplicas: int) -> None:
    """Replicate the VM image on the remote machine."""
    try:
        asyncio.run(replicate_command(step_name, nreplicas=nreplicas))
    except (subprocess.CalledProcessError, PermissionError, OSError) as e:
        raise click.ClickException(
            f"{e}\n"
            "This command requires root privileges. "
            f"Re-run it with: `sudo stee step replicate {step_name} "
            f"--nreplicas {nreplicas}`"
        )


@step.command(name="start")
@click.argument("step_name", required=True)
@click.option(
    "--vcpu", required=True, type=int, help="Number of vCPUs to allocate for the VM."
)
@click.option(
    "--memory",
    required=True,
    type=int,
    help="Amount of memory to allocate for the VM in MB.",
)
@click.option(
    "--ip_address", required=True, help="Static IP address to assign to the VM."
)
@click.option("--mac_address", required=True, help="MAC address to assign to the VM.")
@click.option(
    "--fde",
    required=True,
    type=click.Choice(["plain", "enc", "integ"], case_sensitive=False),
    help="Whether the image is encrypted. Set to 'plain' for unencrypted; 'enc' for encrypted, 'integ' for integrity-protected encrypted image",
)
@click.option(
    "--extra",
    multiple=True,
    callback=parse_key_value,
    help="Additional kwargs in the form KEY=VALUE. Can be used multiple times.",
)
def deploy_vm(
    step_name: str,
    vcpu: int,
    memory: int,
    ip_address: str,
    mac_address: str,
    fde: str,
    extra: dict[str, str],
) -> None:
    """Deploy a VM image."""
    asyncio.run(
        deploy_vm_command(
            step_name, vcpu, memory, ip_address, mac_address, fde=fde, extra=extra
        )
    )


@step.command(name="stop")
@click.argument("step_name", required=True)
@click.option(
    "--force",
    default=False,
    is_flag=True,
    help="Force power off by killing by PID if graceful shutdown fails.",
)
def teardown_vm(step_name: str, force: bool = False) -> None:
    """Execute a command on the VM."""
    asyncio.run(teardown_vm_command(step_name, force=force))


@step.command(name="exec")
@click.option("--test", default=True, is_flag=True, help="Run in test mode.")
@click.option("--quiet", default=False, is_flag=True, help="Run in quiet mode.")
@click.option(
    "--stdin", default=False, is_flag=True, help="Run with stdin enabled on PIPE"
)
@click.argument("step_name", required=True)
@click.argument("command", nargs=-1, required=True)
def execute_on_vm(
    step_name: str,
    command: tuple[str, ...],
    test: bool = False,
    quiet: bool = False,
    stdin: bool = False,
) -> None:
    """Execute a command on the VM."""
    stdout, returncode = asyncio.run(
        execute_on_vm_command(
            step_name,
            command,
            test=test,
            quiet=quiet,
            stdin=stdin,
            decode_errs=False,
            max_attempts=1,
        )
    )
    if stdout:
        print(stdout)
    sys.exit(returncode)


@step.command(name="attach")
@click.argument("step_name", required=True)
def attach_vm(step_name: str) -> None:
    """Attach the local terminal to the VM via SSH (interactive session)."""
    asyncio.run(attach_command(step_name))


@step.command(name="copy")
@click.argument("step_name", required=True)
@click.option("--local_file", required=True)
@click.option("--remote_file", required=True)
@click.option(
    "--tool",
    default="scp",
    help="Tool to use for copying files. Can be 'scp' or 'rsync'. Default is 'scp'.",
)
@click.option(
    "--fetch",
    default=False,
    is_flag=True,
    help="Whether to fetch the file from remote to local.",
)
def copy(
    step_name: str,
    local_file: str,
    remote_file: str,
    tool: str = "scp",
    fetch: bool = False,
) -> None:
    """
    Copy a file or folder from local to remote step VM using `scp` or `rsync`.

    - `step_name`: name of the step (used to load step config)
    - `local_file`: local path (file or directory)
    - `remote_file`: destination path on remote VM
    - `tool`: either 'scp' (default) or 'rsync'

    Prints the copy command's stdout on success, raises on fatal errors.
    """
    if stdout := asyncio.run(
        copy_command(step_name, local_file, remote_file, tool=tool, fetch=fetch)
    ):
        print(stdout)


@step.command(name="inspect")
@click.argument("step_name", required=True)
@click.option("--quiet", default=True, is_flag=True, help="Run in quiet mode.")
def inspect_vm(step_name: str, quiet: bool = True) -> VMInfo:
    """Inspect the VM and return its configuration."""
    return asyncio.run(inspect_vm_command(step_name, quiet=quiet))


@step.command(name="status")
@click.argument("step_name", required=False)
@click.option(
    "--check_remote",
    default=False,
    is_flag=True,
    help="Whether to check the remote host for running VM processes.",
)
def status(step_name: str | None = None, check_remote: bool = False) -> None:
    """Check the status of a specific step or of all steps."""
    asyncio.run(status_command(sn=step_name, check_remote=check_remote))


if __name__ == "__main__":
    stee()
