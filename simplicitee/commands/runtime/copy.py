import logging

from simplicitee.utils import get_logger
from simplicitee.utils.configuration_file import load_step_config
from simplicitee.utils.ssh import run_remote_copy

log = get_logger("simplicitee", level=logging.INFO)


async def copy(step_name, local_file, remote_file, tool="scp", fetch=False):
    """
    Copy a file or folder from local to remote step VM using `scp` or `rsync`.

    - `step_name`: name of the step (used to load step config)
    - `local_file`: local path (file or directory)
    - `remote_file`: destination path on remote VM
    - `tool`: either 'scp' (default) or 'rsync'

    Returns a tuple `(stdout, returncode)` on success, raises on fatal errors.
    """
    # load the configuration so we can reuse ssh settings
    cfg = load_step_config(step_name)

    ssh_config_path = getattr(cfg.remote_config, "ssh_config_path", None)
    remote_host = getattr(cfg.remote_config, "ssh_hostname", None)
    vm_ip = getattr(cfg.runtime, "ip_address", None)
    vm_username = getattr(cfg.vm, "username", None)
    target_user_ip = (vm_username, vm_ip)

    if tool not in ("scp", "rsync"):
        raise ValueError("Unsupported tool; expected 'scp' or 'rsync'")

    # Build and run a local copy command that transfers `local_file` to `remote_file`
    return await run_remote_copy(
        local_file,
        remote_file,
        ssh_config_path=ssh_config_path,
        ssh_hostname=remote_host,
        copy_tool=tool,
        vm_user_ip=target_user_ip,
        test=True,
        fetch=fetch,
        logger=log,
        success_msg="File copied successfully.",
        failure_default_msg="Unknown error during copy.",
    )
