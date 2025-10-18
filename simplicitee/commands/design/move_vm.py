import os
import logging

from simplicitee.utils.ssh import *
from simplicitee.utils.configuration_file import *
from simplicitee import *
from simplicitee.utils import get_logger
log = get_logger('simplicitee', level=logging.INFO)

# TODO: uncomment
async def move_vm(step_name, copy_tool="scp"):
    # check if the step folder and configuration file exist
    step_folder_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name)
    if not os.path.exists(step_folder_path):
        log.error(f"Step folder does not exist: {step_folder_path}")
        return

    # load the configuration file
    conf_file_path = os.path.join(step_folder_path, SIMPLICITEE_STEP_CONF_FILENAME)
    mgr = ConfigManager(conf_file_path)
    cfg = mgr.load()

    image_file_path = os.path.join(step_folder_path, SIMPLICITEE_IMAGE_NAME)
    ovmf_file_path = os.path.join(step_folder_path, SIMPLICITEE_OVMF_NAME)
    remote_step_folder = os.path.join(cfg.remote_config.remote_home, step_name)
    remote_step_image = os.path.join(remote_step_folder, SIMPLICITEE_IMAGE_NAME)
    remote_step_ovmf = os.path.join(remote_step_folder, SIMPLICITEE_OVMF_NAME)

    if not os.path.exists(image_file_path):
        log.error(f"Image file does not exist: {image_file_path}")
        return
    # if not os.path.exists(ovmf_file_path):
    #     log.error(f"OVMF file does not exist: {ovmf_file_path}")
    #     return

    # create the remote directory for the step
    log.info(f"Creating step directory in the remote location: {remote_step_folder}")
    ssh_command = create_ssh_command(cfg.remote_config.ssh_config_path, cfg.remote_config.ssh_hostname, ['mkdir', '-p', remote_step_folder], (None, None), test=True)
    process = await execute_command(ssh_command, stdin=False)
    stdout, stderr = await process.communicate()
    returncode = decode_ssh_returncode(ssh_command, process.returncode)
    out = decode_output(stdout, stderr, returncode, logger=log, success_msg="Remote directory created successfully.", failure_default_msg="Unknown error during remote directory creation.")
    if out[1]: return

    # copy the image file to the remote location
    log.info(f"Copying image file to the remote location: {remote_step_image}")
    copy_command = create_copy_remote_command(cfg.remote_config.ssh_config_path, cfg.remote_config.ssh_hostname, image_file_path, remote_step_image, copy_tool=copy_tool, vm_user_ip=(None, None), test=False)
    print(copy_command)
    process = await execute_command(copy_command, stdin=False)
    stdout, stderr = await process.communicate()
    if copy_tool == "scp":
        returncode = decode_ssh_returncode(copy_command, process.returncode)
    else:
        returncode = process.returncode
    out = decode_output(stdout, stderr, returncode, logger=log, success_msg=f"Image file copied successfully in {remote_step_image}.", failure_default_msg="Unknown error during remote directory creation.")
    if out[1]: return

    # copy the ovmf file to the remote location
    # log.info(f"Copying OVMF file to the remote location: {remote_step_ovmf}")
    # copy_command = create_copy_remote_command(cfg.remote_config.ssh_config_path, cfg.remote_config.ssh_hostname, ovmf_file_path, remote_step_ovmf, copy_tool=copy_tool, vm_user_ip=(None, None), test=False)
    # print(copy_command)
    # process = await execute_command(copy_command, stdin=False)
    # stdout, stderr = await process.communicate()
    # if copy_tool == "scp":
    #     returncode = decode_ssh_returncode(copy_command, process.returncode)
    # else:
    #     returncode = process.returncode
    # out = decode_output(stdout, stderr, returncode, logger=log, success_msg=f"OVMF file copied successfully in {remote_step_ovmf}.", failure_default_msg="Unknown error during remote directory creation.")
    # if out[1]: return