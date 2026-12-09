import logging
import os
import shutil

from simplicitee import *
from simplicitee.utils import get_logger
from simplicitee.utils.configuration_file import *
from simplicitee.utils.ssh import *

log = get_logger("simplicitee", level=logging.INFO)


async def clean(step_name, local=False, remote=False):
    if not local and not remote:
        log.error("At least one of local or remote must be True.")
        return

    if local and not remote:
        log.warning(
            "Cleaning only the local step folder may lead to inconsistencies if the remote folder is not cleaned as well. Do you want to proceed? (y/n)"
        )
        answer = input().strip().lower()
        if answer != "y":
            log.info("Operation cancelled by user.")
            return

    if remote:
        # load the configuration file
        step_folder_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name)
        conf_file_path = os.path.join(step_folder_path, SIMPLICITEE_STEP_CONF_FILENAME)
        mgr = ConfigManager(conf_file_path)
        cfg = mgr.load()
        remote_step_folder = os.path.join(cfg.remote_config.remote_home, step_name)
        log.info(f"Removing remote step folder: {remote_step_folder}")
        ssh_command = create_ssh_command(
            cfg.remote_config.ssh_config_path,
            cfg.remote_config.ssh_hostname,
            ["rm", "-rf", remote_step_folder],
            (None, None),
            test=True,
        )
        process = await execute_command(ssh_command, stdin=False)
        stdout, stderr = await process.communicate()
        returncode = decode_ssh_returncode(ssh_command, process.returncode)
        out = decode_output(
            stdout,
            stderr,
            returncode,
            logger=log,
            success_msg="Remote step folder removed successfully.",
            failure_default_msg="Unknown error during remote step folder removal.",
        )
        if out[1]:
            return

    if local:
        local_step_folder = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name)
        if not os.path.exists(local_step_folder):
            log.error(f"Step folder does not exist: {local_step_folder}")
            return
        log.info(f"Removing local step folder: {local_step_folder}")
        try:
            shutil.rmtree(local_step_folder)
            log.info("Local step folder removed successfully.")
        except OSError as e:
            log.error(f"Error removing local step folder: {e}")
            return
