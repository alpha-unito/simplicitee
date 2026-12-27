import asyncio
import logging
import os
import subprocess
from collections.abc import Iterable, Sequence
from logging import Logger

from simplicitee import STEE_ENC_IMAGE_NAME, STEE_IMAGE_NAME, STEE_INTEG_IMAGE_NAME
from simplicitee.utils import get_logger
from simplicitee.utils.configuration_file import Config
from simplicitee.utils.exception import RemoteOperationError

log = get_logger("simplicitee", level=logging.INFO)


def _host_key_opts(test: bool) -> list[str]:
    if test:
        return [
            "-o",
            "StrictHostKeyChecking=no",
            "-o",
            "UserKnownHostsFile=/dev/null",
        ]
    return ["-o", "StrictHostKeyChecking=accept-new"]


def _ssh_connect_opts(ssh_config_path: str, test: bool) -> list[str]:
    return ["-F", ssh_config_path, *_host_key_opts(test)]


def create_ssh_command(
    ssh_config_path: str,
    ssh_config_host: str,
    command: Iterable[str],
    vm_user_ip: tuple[str | None, str | None] = (None, None),
    test: bool = False,
    control_path: str = "/tmp/ssh-%C",
) -> list[str]:
    """
    Build the SSH command list used to spawn a subprocess to execute a remote command.

    This returns a list suitable for passing to subprocess/asyncio create_subprocess_exec.

    Args:
        ssh_config_path (str): Path to the SSH config file to pass to "ssh -F".
        ssh_config_host (str): Host alias from the ssh config to connect to (or jump host).
        command (iterable): Iterable (list/tuple) of command parts to execute on the remote host.
        vm_user_ip (tuple): Pair (user, ip) describing the target VM. If either element is None
            the function will connect directly to `ssh_config_host`. If both are present a
            ProxyJump (-J) is constructed so ssh connects via the jump host to user@ip.
        test (bool): If True, add options to disable strict host key checking and avoid
            writing to known_hosts (useful for ephemeral/test connections).

    Returns:
        list: A list of command tokens that can be executed with subprocess/asyncio.

    Notes:
        - The function does not perform any shell quoting; callers should pass the command
          as a sequence of already-split arguments (not a single shell string).
    """
    ssh_base = [
        "ssh",
        # # try to reuse an existing connection
        "-o",
        "ControlMaster=auto",
        "-o",
        f"ControlPath={control_path}",
        "-o",
        "ControlPersist=60",
        *_ssh_connect_opts(ssh_config_path, test),
    ]

    # if vm_user_ip is empty, do not add jump host
    if vm_user_ip[0] is None or vm_user_ip[1] is None:
        ssh_base.append(f"{ssh_config_host}")
    else:
        ssh_base.extend(["-J", ssh_config_host])
        ssh_base.append(f"{vm_user_ip[0]}@{vm_user_ip[1]}")
    ssh_command = ssh_base + list(command)
    return ssh_command


async def run_ssh(
    ssh_command: Sequence[str],
    *,
    logger: Logger | None = None,
    decode_errs: bool = True,
) -> tuple[str, int]:
    """
    Run an remote command via SSH."""
    process = await execute_command(ssh_command, stdin=False)
    stdout, stderr = await process.communicate()
    return decode_output(
        stdout,
        stderr,
        process.returncode,
        logger=logger,
        decode_errs=decode_errs,
    )


async def remote_file_exists(
    ssh_config_path: str, ssh_hostname: str, remote_path: str
) -> bool:
    """Check whether a file or directory exists on the remote host."""
    check_ssh_command = create_ssh_command(
        ssh_config_path,
        ssh_hostname,
        ["test", "-e", remote_path],
        (None, None),
        test=True,
    )
    _, returncode = await run_ssh(check_ssh_command)
    return returncode == 0


async def ensure_remote_file_exists(
    cfg: Config, remote_path: str, description: str
) -> None:
    """Check a file exists remotely on the step host, raising if it does not."""
    if not await remote_file_exists(
        cfg.remote_config.ssh_config_path,
        cfg.remote_config.ssh_hostname,
        remote_path,
    ):
        raise RemoteOperationError(f"{description} not found remotely ({remote_path})")


async def run_remote_copy(
    local_path: str,
    remote_path: str,
    *,
    ssh_config_path: str,
    ssh_hostname: str,
    copy_tool: str = "scp",
    vm_user_ip: tuple[str | None, str | None] = (None, None),
    test: bool = False,
    fetch: bool = False,
    logger: Logger | None = None,
) -> tuple[str, int]:
    """Copy a file or directory to/from a remote host."""
    tool = (copy_tool or "scp").lower()

    # Build target string (user@ip:remote_path) or host:remote_path
    target_host = (
        ssh_hostname
        if vm_user_ip[0] is None or vm_user_ip[1] is None
        else f"{vm_user_ip[0]}@{vm_user_ip[1]}"
    )
    target = f"{target_host}:{remote_path}"

    match tool:
        case "rsync":
            # rsync -azP -e "ssh ..." local target
            cmd = ["rsync", "-azP"]
            # Build ssh command string for -e
            ssh_parts = ["ssh"] + _ssh_connect_opts(ssh_config_path, test)
            # If using a jump to reach a VM, add the ProxyJump
            if vm_user_ip[0] is not None and vm_user_ip[1] is not None:
                ssh_parts.extend(["-o", f"ProxyJump={ssh_hostname}"])
            # Join ssh parts into a single string for rsync -e
            cmd.extend(["-e", " ".join(ssh_parts)])
            cmd.extend([target, local_path] if fetch else [local_path, target])
        case "scp":
            # scp -F <config> [options] [-r] local target
            cmd = ["scp", *_ssh_connect_opts(ssh_config_path, test)]
            # Add ProxyJump if targeting a VM via ssh_hostname
            if vm_user_ip[0] is not None and vm_user_ip[1] is not None:
                cmd.extend(["-o", f"ProxyJump={ssh_hostname}"])

            # If local_path exists and is a directory, add recursive flag
            try:
                if os.path.isdir(local_path):
                    cmd.append("-r")
            except OSError:
                log.warning(
                    f"Could not check whether local path is a directory: {local_path}"
                )

            cmd.extend([target, local_path] if fetch else [local_path, target])
        case _:
            raise ValueError(
                f"Unsupported copy tool: {copy_tool}. Supported: scp, rsync"
            )

    return await run_ssh(cmd, logger=logger)


async def execute_command(
    ssh_command: Sequence[str], stdin: bool = False
) -> asyncio.subprocess.Process:
    """Create and return an asyncio subprocess for the given SSH command."""
    if stdin:
        return await asyncio.create_subprocess_exec(
            *ssh_command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
    else:
        return await asyncio.create_subprocess_exec(
            *ssh_command,
            stdin=None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )


def decode_output(
    stdout: bytes | None,
    stderr: bytes | None,
    returncode: int | None,
    logger: Logger | None = None,
    decode_errs: bool = True,
) -> tuple[str, int]:
    """
    Decode stdout/stderr bytes into a human-friendly string and pair with exit code."""
    if (returncode := 0 if returncode is None else returncode) == 0:
        decoded = stdout.decode() if stdout else ""
        if logger is not None and decoded:
            logger.info(decoded)
        return decoded, 0
    else:
        combined = ""
        if decode_errs:
            if out_msg := stdout.decode() if stdout else "":
                combined += f"STDOUT: {out_msg}"
            if err_msg := stderr.decode() if stderr else "":
                if combined:
                    combined += "\n"
                combined += f"STDERR: {err_msg}"
            if logger is not None and combined:
                logger.error(combined)
        return combined, returncode


def execute_local_command(
    command: str | Sequence[str],
    logger: Logger | None = None,
    check: bool = True,
    capture_output: bool = True,
) -> subprocess.CompletedProcess[bytes]:
    """Execute a local shell command synchronously."""
    if isinstance(command, str):
        result = subprocess.run(
            command, shell=True, capture_output=capture_output, check=False, text=False
        )
    else:
        result = subprocess.run(
            command, capture_output=capture_output, check=False, text=False
        )

    if logger and capture_output:
        if result.returncode == 0:
            if result.stdout:
                try:
                    logger.debug(result.stdout.decode())
                except UnicodeDecodeError:
                    # Binary data - just log that we got output
                    logger.debug(f"<binary output: {len(result.stdout)} bytes>")
        else:
            if result.stdout:
                try:
                    logger.error(f"STDOUT: {result.stdout.decode()}")
                except UnicodeDecodeError:
                    logger.error(f"STDOUT: <binary output: {len(result.stdout)} bytes>")
            if result.stderr:
                try:
                    logger.error(f"STDERR: {result.stderr.decode()}")
                except UnicodeDecodeError:
                    logger.error(f"STDERR: <binary output: {len(result.stderr)} bytes>")

    if check and result.returncode != 0:
        raise subprocess.CalledProcessError(
            result.returncode, command, output=result.stdout, stderr=result.stderr
        )

    return result


async def get_vm_process_id(
    step_name: str,
    remote_home: str,
    remote_hypervisor: str,
    ssh_config_path: str,
    ssh_hostname: str,
    test: bool = False,
    logger: Logger | None = None,
) -> str | None:
    """Return the PID of the VM process on the remote host, or None if absent."""
    step_folder = os.path.join(remote_home, step_name)
    find_command = (
        f"pgrep -o -f '^{remote_hypervisor}.*file={os.path.join(step_folder, STEE_IMAGE_NAME)}' "
        f"|| pgrep -o -f '^{remote_hypervisor}.*file={os.path.join(step_folder, STEE_ENC_IMAGE_NAME)}' "
        f"|| pgrep -o -f '^{remote_hypervisor}.*file={os.path.join(step_folder, STEE_INTEG_IMAGE_NAME)}'"
    )
    result, returncode = await run_ssh(
        create_ssh_command(
            ssh_config_path,
            ssh_hostname,
            find_command.split(" "),
            (None, None),
            test=test,
        ),
        logger=logger,
    )
    if returncode == 1:
        # pgrep exits 1 when no process matches: the VM is absent.
        return None
    if returncode != 0:
        # Exit codes other than 0/1 indicate an SSH or command failure
        raise RemoteOperationError(
            f"Failed to inspect the VM process on the remote host "
            f"(exit code {returncode}):\n{result}"
        )
    return result.strip() or None
