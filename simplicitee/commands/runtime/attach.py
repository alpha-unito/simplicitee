import asyncio
import logging
import os
import shlex

from simplicitee.utils import get_logger, paths
from simplicitee.utils.configuration_file import load_step_config
from simplicitee.utils.exception import LocalFileError, RemoteOperationError
from simplicitee.utils.ssh import create_ssh_command, execute_local_command

log = get_logger("simplicitee", level=logging.INFO)


async def attach(step_name: str) -> None:
    """
    Attach the local terminal to the VM for `step_name` via SSH (interactive session).

    Behavior:
      - Loads the step configuration to find the SSH config, jump host and VM IP/user.
      - Builds an SSH command which forces a tty allocation (-t -t) and uses the
        same jump host behavior as other helpers.
      - Runs the SSH client as a blocking subprocess in a thread so the current
        terminal is attached to the remote VM interactively.
    """
    # Validate step folder
    if not os.path.exists(step_folder_path := paths.get_step_folder(step_name)):
        raise LocalFileError(f"Step folder does not exist: {step_folder_path}")

    cfg = load_step_config(step_name)
    ssh_cmd = create_ssh_command(
        cfg.remote_config.ssh_config_path,
        cfg.remote_config.ssh_hostname,
        [],
        (cfg.vm.username, cfg.runtime.ip_address),
        test=True,
        control_path=f"/tmp/ssh-attach-{step_name}",
    )
    # tty allocation flags (-t -t) are present
    ssh_cmd[1:1] = ["-t", "-t"]
    log.info(f"Attaching to VM with: {shlex.join(ssh_cmd)}")

    # inherit the terminal, so set capture_output=False and check=False
    try:
        result = await asyncio.to_thread(
            execute_local_command, ssh_cmd, log, False, False
        )
    except OSError as e:
        raise RemoteOperationError(f"SSH attach error: {e}") from e

    if result.returncode:
        raise RemoteOperationError(f"SSH attach failed: returncode={result.returncode}")
