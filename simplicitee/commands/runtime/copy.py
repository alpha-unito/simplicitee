import logging

from simplicitee.utils import get_logger
from simplicitee.utils.configuration_file import load_step_config
from simplicitee.utils.exception import RemoteOperationError, ValidationError
from simplicitee.utils.ssh import run_remote_copy

log = get_logger("simplicitee", level=logging.INFO)


async def copy(
    step_name: str,
    local_file: str,
    remote_file: str,
    tool: str = "scp",
    fetch: bool = False,
) -> str:
    """
    Copy a file or folder from local to remote step VM using `scp` or `rsync`.

    - `step_name`: name of the step (used to load step config)
    - `local_file`: local path (file or directory)
    - `remote_file`: destination path on remote VM
    - `tool`: either 'scp' (default) or 'rsync'

    Returns the copy command's stdout on success, raises on fatal errors.
    """
    # load the configuration so we can reuse ssh settings
    cfg = load_step_config(step_name)
    target_user_ip: tuple[str | None, str | None] = (
        cfg.vm.username,
        cfg.runtime.ip_address,
    )

    if tool not in ("scp", "rsync"):
        raise ValidationError("Unsupported tool; expected 'scp' or 'rsync'")

    # Build and run a local copy command that transfers `local_file` to `remote_file`
    stdout, returncode = await run_remote_copy(
        local_file,
        remote_file,
        ssh_config_path=cfg.remote_config.ssh_config_path,
        ssh_hostname=cfg.remote_config.ssh_hostname,
        copy_tool=tool,
        vm_user_ip=target_user_ip,
        test=True,
        fetch=fetch,
        logger=log,
    )
    if returncode:
        raise RemoteOperationError(
            f"File {local_file} copy failed with returncode {returncode}: {stdout}"
        )
    log.info(f"File {local_file} copied successfully to {remote_file}.")
    return stdout
