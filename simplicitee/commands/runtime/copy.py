import logging
import os

from simplicitee import SIMPLICITEE_STEP_CONF_FILENAME, SIMPLICITEE_STEPS_FOLDER
from simplicitee.utils import get_logger
from simplicitee.utils.configuration_file import ConfigManager
from simplicitee.utils.ssh import (
    create_copy_remote_command,
    decode_output,
    decode_ssh_returncode,
    execute_command,
)

log = get_logger("simplicitee", level=logging.INFO)


def _build_scp_command(
    local_file,
    remote_file,
    target_user_ip,
    recursive=False,
    ssh_config=None,
    control_path=None,
):
    user, ip = target_user_ip
    scp_cmd = []
    if ssh_config:
        scp_cmd.extend(["scp", "-F", ssh_config])
    else:
        scp_cmd.append("scp")
    if control_path:
        scp_cmd.extend(["-o", f"ControlPath={control_path}"])
    if recursive:
        scp_cmd.append("-r")
    scp_cmd.extend([local_file, f"{user}@{ip}:{remote_file}"])
    return " ".join(scp_cmd)


def _build_rsync_command(
    local_file,
    remote_file,
    target_user_ip,
    recursive=False,
    ssh_config=None,
    control_path=None,
):
    user, ip = target_user_ip
    rsync_cmd = ["rsync", "-avz"]
    if recursive and os.path.isdir(local_file):
        rsync_cmd.append("--recursive")
    ssh_opts = []
    if ssh_config:
        ssh_opts.append(f"-F {ssh_config}")
    if control_path:
        ssh_opts.append(f"-o ControlPath={control_path}")
    if ssh_opts:
        ssh_opts_str = " ".join(ssh_opts)
        rsync_cmd.extend(["-e", f"ssh {ssh_opts_str}"])
    rsync_cmd.extend([local_file, f"{user}@{ip}:{remote_file}"])
    return " ".join(rsync_cmd)


async def copy(step_name, local_file, remote_file, tool="scp", fetch=False):
    """
    Copy a file or folder from local to remote step VM using `scp` or `rsync`.

    - `step_name`: name of the step (used to load step config)
    - `local_file`: local path (file or directory)
    - `remote_file`: destination path on remote VM
    - `tool`: either 'scp' (default) or 'rsync'

    Returns a tuple `(stdout, returncode)` on success, raises on fatal errors.
    """
    # validate step folder and load its configuration so we can reuse ssh settings
    step_folder_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name)
    if not os.path.exists(step_folder_path):
        raise FileNotFoundError(f"Step folder does not exist: {step_folder_path}")

    conf_file_path = os.path.join(step_folder_path, SIMPLICITEE_STEP_CONF_FILENAME)
    mgr = ConfigManager(conf_file_path)
    cfg = mgr.load()

    ssh_config_path = getattr(cfg.remote_config, "ssh_config_path", None)
    remote_host = getattr(cfg.remote_config, "ssh_hostname", None)
    vm_ip = getattr(cfg.runtime, "ip_address", None)
    vm_username = getattr(cfg.vm, "username", None)
    target_user_ip = (vm_username, vm_ip)

    if tool not in ("scp", "rsync"):
        raise ValueError("Unsupported tool; expected 'scp' or 'rsync'")

    # Build a local copy command that will transfer `local_file` to `remote_file`
    copy_cmd = create_copy_remote_command(
        ssh_config_path,
        remote_host,
        local_file,
        remote_file,
        copy_tool=tool,
        vm_user_ip=target_user_ip,
        test=True,
        fetch=fetch,
    )

    # Execute locally (this runs scp/rsync from the host to the target) using async subprocess
    process = await execute_command(copy_cmd, stdin=False)
    stdout, stderr = await process.communicate()
    if tool == "scp":
        returncode = decode_ssh_returncode(copy_cmd, process.returncode)
    else:
        returncode = process.returncode

    out = decode_output(
        stdout,
        stderr,
        returncode,
        logger=log,
        success_msg="File copied successfully.",
        failure_default_msg="Unknown error during copy.",
    )
    return out
