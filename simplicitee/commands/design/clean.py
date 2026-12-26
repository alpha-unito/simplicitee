import logging
import os
import shutil

from simplicitee.utils import get_logger, paths
from simplicitee.utils.configuration_file import load_step_config
from simplicitee.utils.exception import (
    LocalFileError,
    RemoteOperationError,
    ValidationError,
)
from simplicitee.utils.ssh import (
    create_ssh_command,
    run_ssh,
)

log = get_logger("simplicitee", level=logging.INFO)


async def clean(step_name: str, local: bool = False, remote: bool = False) -> None:
    if not local and not remote:
        raise ValidationError("At least one of local or remote must be True.")

    if local and not remote:
        log.warning(
            "Cleaning only the local step folder may lead to inconsistencies if the "
            "remote folder is not cleaned as well. Do you want to proceed? (y/n)"
        )
        answer = input().strip().lower()
        if answer != "y":
            log.info("Operation cancelled by user.")
            return

    if remote:
        # load the configuration file
        cfg = load_step_config(step_name)
        remote_step_folder = os.path.join(cfg.remote_config.remote_home, step_name)
        log.info(f"Removing remote step folder: {remote_step_folder}")
        ssh_command = create_ssh_command(
            cfg.remote_config.ssh_config_path,
            cfg.remote_config.ssh_hostname,
            ["rm", "-rf", remote_step_folder],
            (None, None),
            test=True,
        )
        _, returncode = await run_ssh(
            ssh_command,
            logger=log,
        )
        if returncode:
            raise RemoteOperationError(
                f"Failed to remove remote step folder: {remote_step_folder}"
            )
        log.info(f"Remote step folder {remote_step_folder} removed successfully.")

    if local:
        local_step_folder = paths.get_step_folder(step_name)
        if not os.path.exists(local_step_folder):
            log.info(
                f"Local step folder {local_step_folder} does not exist; nothing to remove."
            )
        else:
            try:
                log.info(f"Removing local step folder: {local_step_folder}")
                shutil.rmtree(local_step_folder)
                log.info(f"Local step folder {local_step_folder} removed successfully.")
            except OSError as e:
                raise LocalFileError(
                    f"Failed to remove local step folder {local_step_folder}: {e}"
                ) from e
