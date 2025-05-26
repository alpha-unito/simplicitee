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