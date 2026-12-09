import asyncio
import logging
import os
import shlex
import subprocess

from simplicitee import *
from simplicitee.utils import get_logger
from simplicitee.utils.configuration_file import *
from simplicitee.utils.ssh import *

log = get_logger("simplicitee", level=logging.INFO)


async def attach(step_name):
    """
    Attach the local terminal to the VM for `step_name` via SSH (interactive session).

    Behavior:
      - Loads the step configuration to find the SSH config, jump host and VM IP/user.
      - Builds an SSH command which forces a tty allocation (-t -t) and uses the
        same jump host behavior as other helpers.
      - Runs the SSH client as a blocking subprocess in a thread so the current
        terminal is attached to the remote VM interactively.

    Returns:
      exit code (int) from the SSH client (0 on success, non-zero on failure).
    """
    # Validate step folder
    step_folder_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name)
    if not os.path.exists(step_folder_path):
        log.error(f"Step folder does not exist: {step_folder_path}")
        return 1

    # Load configuration
    conf_file_path = os.path.join(step_folder_path, SIMPLICITEE_STEP_CONF_FILENAME)
    mgr = ConfigManager(conf_file_path)
    cfg = mgr.load()

    ssh_config_path = cfg.remote_config.ssh_config_path
    remote_host = cfg.remote_config.ssh_hostname
    vm_username = getattr(cfg.vm, "username", None)
    vm_ip = getattr(cfg.runtime, "ip_address", None)

    # ssh command without a remote shell command for interactive session
    ssh_cmd = create_ssh_command(
        ssh_config_path,
        remote_host,
        [],
        (vm_username, vm_ip),
        test=True,
        control_path=f"/tmp/ssh-attach-{step_name}",
    )
    # tty allocation flags (-t -t) are present
    ssh_cmd[1:1] = ["-t", "-t"]
    cmd_to_run = shlex.join(ssh_cmd)
    log.info(f"Attaching to VM with: {cmd_to_run}")

    try:
        # inherit the terminal, so set capture_output=False and check=False
        result = await asyncio.to_thread(
            execute_local_command, ssh_cmd, log, False, False
        )
        return getattr(result, "returncode", 0)
    except subprocess.CalledProcessError as e:
        log.error(f"SSH attach failed: returncode={e.returncode}")
        return e.returncode
    except OSError as e:
        log.error(f"SSH attach error: {e}")
        return 1
