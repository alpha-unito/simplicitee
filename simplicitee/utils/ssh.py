import asyncio
import logging
import os
import subprocess

from simplicitee import STEE_ENC_IMAGE_NAME, STEE_IMAGE_NAME, STEE_INTEG_IMAGE_NAME
from simplicitee.utils import get_logger

log = get_logger("simplicitee", level=logging.INFO)


def create_ssh_command(
    ssh_config_path,
    ssh_config_host,
    command,
    vm_user_ip=(None, None),
    test=False,
    control_path="/tmp/ssh-%C",
):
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
        "-F",
        ssh_config_path,
        # # try to reuse an existing connection
        "-o",
        "ControlMaster=auto",
        "-o",
        f"ControlPath={control_path}",
        "-o",
        "ControlPersist=60",
    ]
    if test:
        ssh_base.extend(
            ["-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null"]
        )
    else:
        ssh_base.extend(["-o", "StrictHostKeyChecking=accept-new"])

    # if vm_user_ip is empty, do not add jump host
    if vm_user_ip[0] is None or vm_user_ip[1] is None:
        ssh_base.append(f"{ssh_config_host}")
    else:
        ssh_base.extend(["-J", ssh_config_host])
        ssh_base.append(f"{vm_user_ip[0]}@{vm_user_ip[1]}")
    # ssh_command = ssh_base + [shlex.quote(arg) for arg in command]
    ssh_command = ssh_base + list(command)
    return ssh_command


def create_copy_remote_command(
    ssh_config_path,
    ssh_config_host,
    local_path,
    remote_path,
    copy_tool="scp",
    vm_user_ip=(None, None),
    test=False,
    fetch=False,
):
    """
    Build a local copy command that transfers `local_path` to `remote_path` on the target
    machine using either `scp` or `rsync` and reuses the SSH config and jump behavior
    used by `create_ssh_command()`.

    The returned value is a list of tokens suitable for passing to `execute_command()`
    (i.e. a program name followed by argument strings).

    Args:
        ssh_config_path (str): Path to SSH config file to pass to ssh/scp.
        ssh_config_host (str): Host alias (from SSH config) used as direct target or
            as the ProxyJump when `vm_user_ip` is provided.
        local_path (str): Local file or directory to copy.
        remote_path (str): Destination path on the remote host. When necessary the
            function will build a user@host:remote_path target.
        copy_tool (str): Either 'scp' or 'rsync' (case-insensitive).
        vm_user_ip (tuple): Optional (user, ip) to target a VM via the ssh_config_host
            as a jump host. If both elements are None the `ssh_config_host` is used
            directly as the target.
        test (bool): If True, disable strict host key checking and avoid known_hosts.

    Returns:
        list: Command tokens for subprocess execution.

    Notes:
        - If `local_path` exists locally and is a directory, scp will receive -r.
        - For rsync the -a flag is used which already handles directories.
    """
    tool = (copy_tool or "scp").lower()

    # Helper to build common ssh options
    def _ssh_opts_list():
        opts = ["-F", ssh_config_path]
        if test:
            opts.extend(
                ["-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null"]
            )
        else:
            opts.extend(["-o", "StrictHostKeyChecking=accept-new"])
        return opts

    # Build target string (user@ip:remote_path) or host:remote_path
    if vm_user_ip[0] is None or vm_user_ip[1] is None:
        target_host = f"{ssh_config_host}"
    else:
        # when targeting a VM, the ssh_config_host is used as jump
        target_host = f"{vm_user_ip[0]}@{vm_user_ip[1]}"

    target = f"{target_host}:{remote_path}"

    # Prefer rsync when requested
    if tool == "rsync":
        # rsync -azP -e "ssh ..." local target
        cmd = ["rsync", "-azP"]
        # Build ssh command string for -e
        ssh_parts = ["ssh"] + _ssh_opts_list()
        # If using a jump to reach a VM, add -J <jump>
        if vm_user_ip[0] is not None and vm_user_ip[1] is not None:
            ssh_parts.extend(["-J", ssh_config_host])
        # Join ssh parts into a single string for rsync -e
        cmd.extend(["-e", " ".join(ssh_parts)])
        if fetch:
            # swap local and target for fetch
            cmd.extend([target, local_path])
        else:
            cmd.extend([local_path, target])
        return cmd

    elif tool == "scp":
        # scp -F <config> [options] [-r] local target
        cmd = ["scp"]
        cmd.extend(["-F", ssh_config_path])
        if test:
            cmd.extend(
                ["-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null"]
            )
        else:
            cmd.extend(["-o", "StrictHostKeyChecking=accept-new"])
        # Add ProxyJump if targeting a VM via the ssh_config_host
        if vm_user_ip[0] is not None and vm_user_ip[1] is not None:
            cmd.extend(["-o", f"ProxyJump={ssh_config_host}"])

        # If local_path exists and is a directory, add recursive flag
        try:
            if os.path.isdir(local_path):
                cmd.append("-r")
        except OSError:
            log.warning(
                f"Could not check whether local path is a directory: {local_path}"
            )

        if fetch:
            # swap local and target for fetch
            cmd.extend([target, local_path])
        else:
            cmd.extend([local_path, target])
        return cmd

    else:
        raise ValueError(f"Unsupported copy tool: {copy_tool}. Supported: scp, rsync")


async def run_ssh(
    ssh_command,
    *,
    logger=None,
    success_msg=None,
    failure_default_msg=None,
    decode_scp=False,
    decode_errs=True,
):
    """
    Run an remote command via SSH."""
    process = await execute_command(ssh_command, stdin=False)
    stdout, stderr = await process.communicate()
    if decode_scp and ssh_command[0] == "scp":
        returncode = decode_ssh_returncode(ssh_command, process.returncode)
    elif decode_scp:
        returncode = process.returncode
    else:
        returncode = decode_ssh_returncode(ssh_command, process.returncode)
    return decode_output(
        stdout,
        stderr,
        returncode,
        logger=logger,
        success_msg=success_msg,
        failure_default_msg=failure_default_msg,
        decode_errs=decode_errs,
    )


async def remote_file_exists(ssh_config_path, ssh_hostname, remote_path):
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


async def run_remote_copy(
    local_path,
    remote_path,
    *,
    ssh_config_path,
    ssh_hostname,
    copy_tool="scp",
    vm_user_ip=(None, None),
    test=False,
    fetch=False,
    logger=None,
    success_msg=None,
    failure_default_msg=None,
):
    """Copy a file or directory to/from a remote host."""
    copy_command = create_copy_remote_command(
        ssh_config_path,
        ssh_hostname,
        local_path,
        remote_path,
        copy_tool=copy_tool,
        vm_user_ip=vm_user_ip,
        test=test,
        fetch=fetch,
    )
    return await run_ssh(
        copy_command,
        logger=logger,
        success_msg=success_msg,
        failure_default_msg=failure_default_msg,
        decode_scp=True,
    )


def run_root(cmd, logger=None, **kwargs):
    """Run a command with root privileges."""
    if os.geteuid() != 0 and (not cmd or cmd[0] != "sudo"):
        cmd = ["sudo"] + cmd
    return execute_local_command(cmd, logger=logger, **kwargs)


def execute_command(ssh_command, stdin=False):
    """Create and return an asyncio subprocess for the given SSH command."""
    if stdin:
        return asyncio.create_subprocess_exec(
            *ssh_command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
    else:
        return asyncio.create_subprocess_exec(
            *ssh_command,
            stdin=None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )


def decode_ssh_returncode(ssh_command, returncode):
    """Normalize SSH return codes to more intuitive exit codes."""
    return (
        0
        if ssh_command[:2] == ["sudo", "shutdown"] and returncode == 255
        else returncode
    )


def decode_output(
    stdout,
    stderr,
    returncode,
    logger=None,
    success_msg=None,
    failure_default_msg=None,
    decode_errs=True,
):
    """
    Decode stdout/stderr bytes into a human-friendly string and pair with exit code."""
    if returncode == 0:
        decoded = stdout.decode() if stdout else ""
        if logger is not None:
            if decoded:
                logger.info(decoded)
            if success_msg:
                logger.info(success_msg)
        return decoded, 0
    else:
        if decode_errs:
            out_msg = stdout.decode() if stdout else ""
            err_msg = stderr.decode() if stderr else ""
            combined = f"STDOUT: {out_msg}\nSTDERR: {err_msg}"
        else:
            combined = ""
        if logger is not None:
            if combined:
                logger.error(combined)
            if failure_default_msg:
                logger.error(failure_default_msg)
        return combined, returncode


def execute_local_command(command, logger=None, check=True, capture_output=True):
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


def find_vm_process_cmd(step_name, remote_home, remote_hypervisor):
    """Returns command to locate the VM process for a given step."""
    disk = os.path.join(remote_home, step_name, STEE_IMAGE_NAME)
    enc_disk = os.path.join(remote_home, step_name, STEE_ENC_IMAGE_NAME)
    integ_disk = os.path.join(remote_home, step_name, STEE_INTEG_IMAGE_NAME)
    find_command = f"pgrep -f '^{remote_hypervisor}.*file={disk}'"
    find_command += f" || pgrep -f '^{remote_hypervisor}.*file={enc_disk}'"
    find_command += f" || pgrep -f '^{remote_hypervisor}.*file={integ_disk}'"
    return find_command
