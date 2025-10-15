import paramiko
from paramiko.config import SSHConfig
from pathlib import Path

def load_ssh_config(ssh_config_path):
    """
    Load and parse the SSH configuration file.

    Args:
        ssh_config_path (str): Path to the SSH configuration file.

    Returns:
        SSHConfig: Parsed SSH configuration object.

    Raises:
        RuntimeError: If the SSH configuration file cannot be loaded.
    """
    try:
        config_file = Path(ssh_config_path).expanduser()
        with open(config_file) as f:
            ssh_config = SSHConfig()
            ssh_config.parse(f)
        return ssh_config
    except Exception as e:
        raise RuntimeError(f"Failed to load SSH config: {e}")

def resolve_host_config(ssh_config_path, host_alias):
    """
    Resolve the configuration for a specific host alias.

    Args:
        ssh_config_path (str): Path to the SSH configuration file.
        host_alias (str): Host alias to resolve.

    Returns:
        dict: Resolved host configuration including hostname, user, identity file, proxy jump, and port.

    Raises:
        RuntimeError: If the host configuration cannot be resolved.
    """
    try:
        ssh_config = load_ssh_config(ssh_config_path)
        host_config = ssh_config.lookup(host_alias)
        return {
            'hostname': host_config.get('hostname', host_alias),
            'user': host_config.get('user'),
            'identityfile': host_config.get('identityfile', [None])[0],
            'proxyjump': host_config.get('proxyjump'),
            'port': int(host_config.get('port', 22)),
        }
    except Exception as e:
        raise RuntimeError(f"Failed to resolve host config for '{host_alias}': {e}")

def load_private_key(key_path):
    """
    Load a private key from the specified path.

    Args:
        key_path (str): Path to the private key file.

    Returns:
        Ed25519Key or RSAKey: Loaded private key object.

    Raises:
        RuntimeError: If the private key cannot be loaded.
    """
    try:
        expanded_path = Path(key_path).expanduser()
        try:
            # Try Ed25519 first
            return paramiko.Ed25519Key(filename=str(expanded_path))
        except Exception:
            # Fallback to RSA
            return paramiko.RSAKey(filename=str(expanded_path))
    except Exception as e:
        raise RuntimeError(f"Failed to load private key '{key_path}': {e}")

def connect_with_jump_chain(ssh_config_path, host_alias):
    """
    Establish an SSH connection to a host, optionally using a proxy jump chain.

    Args:
        ssh_config_path (str): Path to the SSH configuration file.
        host_alias (str): Host alias to connect to.

    Returns:
        SSHClient: Connected SSH client object.

    Raises:
        RuntimeError: If the SSH connection fails.
    """
    # Resolve the host configuration
    host_cfg = resolve_host_config(ssh_config_path, host_alias)
    key = load_private_key(host_cfg['identityfile'])

    proxy_sock = None
    if host_cfg['proxyjump']:
        # Support multiple proxy jumps
        jumps = [j.strip() for j in host_cfg['proxyjump'].split(',')]
        # Recursive call: connect to the first jump host
        proxy_channel = connect_with_jump_chain(ssh_config_path, jumps[0])

        # Open a direct-tcpip channel from jump to target
        jump_transport = proxy_channel.get_transport()
        proxy_sock = jump_transport.open_channel(
            "direct-tcpip",
            (host_cfg['hostname'], host_cfg['port']),
            ('127.0.0.1', 0)
        )

    # Connect to the actual host, either directly or via the channel
    try:
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect(
            hostname=host_cfg['hostname'],
            username=host_cfg['user'],
            port=host_cfg['port'],
            pkey=key,
            sock=proxy_sock
        )
        return client
    except Exception as e:
        raise RuntimeError(f"SSH connection failed to host '{host_alias}': {e}")


def execute_remote_command(ssh_config_path, host_alias, command):
    """
    Execute a command on a remote host via SSH.

    Args:
        ssh_config_path (str): Path to the SSH configuration file.
        host_alias (str): Host alias to connect to.
        command (str): Command to execute on the remote host.

    Returns:
        str: Output of the executed command.

    Raises:
        RuntimeError: If the command execution fails or returns an error.
    """
    client = connect_with_jump_chain(ssh_config_path, host_alias)

    try:
        stdin, stdout, stderr = client.exec_command(command)
        out = stdout.read().decode()
        err = stderr.read().decode()
        if err:
            raise RuntimeError(f"Remote error: {err.strip()}")
        return out.strip()
    finally:
        client.close()










import os
import asyncio

from simplicitee import *
from simplicitee.utils.configuration_file import *

def create_ssh_command(ssh_config_path, ssh_config_host, command, vm_user_ip=(None, None), test=False):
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
        "-F", ssh_config_path
    ]
    if test:
        ssh_base.extend([
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null"
        ])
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

def create_copy_remote_command(ssh_config_path, ssh_config_host, local_path, remote_path, copy_tool="scp", vm_user_ip=(None, None), test=False):
    """
    Build a local copy command that transfers `local_path` to `remote_path` on the target
    machine using either `scp` or `rsync` and re-uses the SSH config and jump behavior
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
            opts.extend(["-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null"])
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
        # rsync -az -e "ssh ..." local target
        cmd = ["rsync", "-az"]
        # Build ssh command string for -e
        ssh_parts = ["ssh"] + _ssh_opts_list()
        # If using a jump to reach a VM, add -J <jump>
        if vm_user_ip[0] is not None and vm_user_ip[1] is not None:
            ssh_parts.extend(["-J", ssh_config_host])
        # Join ssh parts into a single string for rsync -e
        cmd.extend(["-e", " ".join(ssh_parts)])
        cmd.extend([local_path, target])
        return cmd

    elif tool == "scp":
        # scp -F <config> [options] [-r] local target
        cmd = ["scp"]
        cmd.extend(["-F", ssh_config_path])
        if test:
            cmd.extend(["-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null"])
        else:
            cmd.extend(["-o", "StrictHostKeyChecking=accept-new"])
        # Add ProxyJump if targeting a VM via the ssh_config_host
        if vm_user_ip[0] is not None and vm_user_ip[1] is not None:
            cmd.extend(["-o", f"ProxyJump={ssh_config_host}"])

        # If local_path exists and is a directory, add recursive flag
        try:
            if os.path.isdir(local_path):
                cmd.append("-r")
        except Exception:
            # If we can't stat the path, don't fail here; user may be copying from stdin or similar.
            pass

        cmd.extend([local_path, target])
        return cmd

    else:
        raise ValueError(f"Unsupported copy tool: {copy_tool}. Supported: scp, rsync")

def execute_command(ssh_command, stdin=False):
    """
    Create and return an asyncio subprocess for the given SSH command.

    Args:
        ssh_command (list): Command list as produced by `create_ssh_command`.
        stdin (bool): If True, open a stdin pipe and drop stdout/stderr (DEVNULL). If False,
            capture stdout and stderr to be read by the caller.

    Returns:
        asyncio.subprocess.Process: A coroutine result when awaited yields the Process object.

    Note:
        This function calls `asyncio.create_subprocess_exec` and therefore returns an awaitable
        — callers should `await` the call to obtain the running Process instance.
    """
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
            stdin=None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )

def decode_ssh_returncode(ssh_command, returncode):
    """
    Normalize certain SSH return codes to more intuitive exit codes.

    The SSH client commonly returns 255 when the remote side forcibly closes the
    connection (for example during a remote shutdown). For the specific case where the
    intended remote command is `sudo shutdown ...` this function maps the SSH returncode
    of 255 to 0 to indicate success from the caller's perspective.

    Args:
        ssh_command (list): The command list that was executed (first elements compared).
        returncode (int): The raw return code from the SSH subprocess.

    Returns:
        int: The decoded/normalized return code.
    """
    if ssh_command[:2] == ["sudo", "shutdown"] and returncode == 255:
        return 0
    else:
        return returncode


def decode_output(stdout, stderr, returncode, logger=None, success_msg=None, failure_default_msg=None):
    """
    Decode stdout/stderr bytes into a human-friendly string and pair with exit code.

    Behavior:
      - If `returncode` is 0, returns a tuple (decoded_stdout, 0). If stdout is empty
        an empty string is returned as the first element.
      - If `returncode` is non-zero, returns a single string containing both STDOUT and
        STDERR prefixed sections and the original non-zero returncode.

    Args:
        stdout (bytes or None): Captured stdout from the subprocess.
        stderr (bytes or None): Captured stderr from the subprocess.
        returncode (int): Exit code of the subprocess.

    Returns:
        tuple: (str, int) where the string is either the decoded stdout (on success)
               or a combined STDOUT/STDERR message (on failure), and int is the
               corresponding exit code.
    """
    if returncode == 0:
        decoded = stdout.decode() if stdout else ""
        if logger is not None:
            if decoded:
                logger.info(decoded)
            if success_msg:
                logger.info(success_msg)
        return decoded, 0
    else:
        out_msg = stdout.decode() if stdout else ""
        err_msg = stderr.decode() if stderr else ""
        combined = f"STDOUT: {out_msg}\nSTDERR: {err_msg}"
        if logger is not None:
            if combined:
                logger.error(combined)
            if failure_default_msg:
                logger.error(failure_default_msg)
        return combined, returncode



