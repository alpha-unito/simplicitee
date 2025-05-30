import asyncio
import logging
import os
import shlex
import traceback
import sys

from stee import CONF_FOLDER
from stee.utils.configuration_file import ConfigurationFile

MAX_ATTEMPTS = 1000


def create_process(step_name, command, test, stdin):
    conf_file_path = os.path.join(CONF_FOLDER, step_name, "conf.toml")
    config = ConfigurationFile(conf_file_path)
    ssh_config = config.get_ssh_config()
    network_config = config.data.get("launch", {}).get("network", {})
    ssh_config_path = ssh_config.get("path")
    jump_host = ssh_config.get("host")
    vm_ip = network_config.get("ip_address")
    if not ssh_config_path or not jump_host or not vm_ip:
        logging.error(
            "SSH or network configuration is incomplete. Ensure 'path', 'host', and 'ip_address' are set in the TOML file.")
        return
    ssh_base = [
        "ssh",
        "-F", ssh_config_path,
        "-J", jump_host,
        f"ubuntu@{vm_ip}"
    ]
    if test:
        ssh_base.extend([
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null"
        ])
    # ssh_command = ssh_base + [shlex.quote(arg) for arg in command]
    ssh_command = ssh_base + command
    if stdin:
        return asyncio.create_subprocess_exec(
            *ssh_command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL
        )
    else:
        return asyncio.create_subprocess_exec(
            *ssh_command,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )


async def execute_on_vm(step_name, command, test=False, quiet=False, stdin=False):
    """
    Asynchronously executes a shell command on a remote VM over SSH, with automatic retries on failure.

    Args:
        step_name (str): The name of the step, used to locate the configuration file for SSH and network details.
        command (list): The shell command to execute on the remote VM, as a list of arguments.
        test (bool, optional): If True, disables strict host key checking for SSH (useful for testing). Defaults to False.
        quiet (bool, optional): If True, sets logging level to ERROR to suppress most output. Defaults to False.

    Returns:
        int: 0 if the command succeeds, or the process return code after maximum attempts.
             Returns 0 immediately if the VM is successfully shut down.
             Returns 1 if the process could not be started.
    """
    if quiet:
        logging.getLogger().setLevel(logging.ERROR)
    else:
        logging.getLogger().setLevel(logging.INFO)

    attempt = 0
    while attempt < MAX_ATTEMPTS:
        attempt += 1
        try:
            proc = await create_process(step_name, command, test, stdin)
            stdout, stderr = await proc.communicate()
            # logging.warning(f"MY3 stdout: {repr(stdout)}, stderr: {repr(stderr)}")
            if proc.returncode == 0:
                if stdout:
                    print(stdout.decode(), end='')
                return 0
            if command[:2] == ["sudo", "shutdown"] and proc.returncode == 255:
                logging.info("VM has been shut down successfully.")
                return 0
            else:
                err_msg = stderr.decode() if stderr else ""
                logging.warning(f"\nAttempt {attempt}: Error executing command on VM: {err_msg}\n")
        except Exception as e:
            exc_type, exc_value, exc_tb = sys.exc_info()
            fname = traceback.extract_tb(exc_tb)[-1].filename
            lineno = traceback.extract_tb(exc_tb)[-1].lineno
            logging.warning(
                f"\nAttempt {attempt}: Exception executing command on VM: {e} (File: {fname}, Line: {lineno})\n"
            )
        await asyncio.sleep(5)
    logging.error(f"Failed after {MAX_ATTEMPTS} attempts.")
    return proc.returncode if 'proc' in locals() else 1

async def teardown_vm(step_name):
    return await execute_on_vm(step_name, ["sudo", "shutdown", "-h", "now"], test=True, quiet=True, stdin=False)

async def test_command(step_name):
    command = ['sh', '-c', 'echo bWtkaXIgLW0gNzc3IC1wIC9ob21lL3VidW50dSAyPiYx | base64 -d | sh']
    print(f"Testing command execution on VM... {command}")
    return await execute_on_vm(step_name, command, test=True, quiet=False, stdin=False)