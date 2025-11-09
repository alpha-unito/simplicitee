import logging 
import asyncio

from simplicitee.utils.ssh import *
from simplicitee.utils.configuration_file import *
from simplicitee import *
from simplicitee.utils import get_logger
log = get_logger('simplicitee', level=logging.INFO)

MAX_ATTEMPTS = 1000
ATTEMPT_DELAY_SECONDS = 5

def create_process(step_name, command, test=True, quiet=False, stdin=False):
    # if quiet set logging level on None
    if quiet:
        previous_level = log.level 
        log.setLevel(logging.CRITICAL)

    # check if the step folder and configuration file exist
    step_folder_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name)
    if not os.path.exists(step_folder_path):
        log.error(f"Step folder does not exist: {step_folder_path}")
        raise FileNotFoundError(f"Step folder does not exist: {step_folder_path}")
    
    # load the configuration file
    conf_file_path = os.path.join(step_folder_path, SIMPLICITEE_STEP_CONF_FILENAME)
    mgr = ConfigManager(conf_file_path)
    cfg = mgr.load()

    ssh_config_path = cfg.remote_config.ssh_config_path
    remote_host = cfg.remote_config.ssh_hostname
    remote_home = cfg.remote_config.remote_home
    hypervisor = cfg.remote_config.remote_hypervisor
    hardware_type = cfg.remote_config.hardware_type
    vm_ip = cfg.runtime.ip_address
    vm_username = cfg.vm.username

    # create the SSH command
    ssh_cmd = create_ssh_command(ssh_config_path, remote_host, command, (vm_username, vm_ip), test=test)
    return execute_command(ssh_cmd, stdin=stdin)

async def execute_on_vm(step_name, command, test=True, quiet=False, stdin=False, max_attempts=MAX_ATTEMPTS):
    # if quiet set logging level on None
    if quiet:
        previous_level = log.level 
        log.setLevel(logging.CRITICAL)
    # quick early check for step folder (keep behaviour from before)
    step_folder_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name)
    if not os.path.exists(step_folder_path):
        log.error(f"Step folder does not exist: {step_folder_path}")
        return

    attempt = 0
    while attempt < MAX_ATTEMPTS:
        attempt += 1
        try:
            # build and spawn the SSH process via create_process()
            # create_process will construct the SSH command and return the coroutine from execute_command
            proc_coro = create_process(step_name, command, test=test, quiet=quiet, stdin=stdin)
            log.info(f"Executing command (attempt {attempt}/{MAX_ATTEMPTS})")
            process = await proc_coro
            stdout, stderr = await process.communicate()
            # decode returncode — pass the remote `command` (not the internal ssh wrapper)
            returncode = decode_ssh_returncode(command, process.returncode)
            out = decode_output(stdout, stderr, returncode, logger=log, success_msg="Command executed successfully", failure_default_msg="Unknown error during command execution.")
            if out[0] and out[1] == 0:
                log.info(out[0])
            if quiet: log.setLevel(previous_level)
            return out
        except Exception as e:
            log.warning(f"Command execution failed (attempt {attempt}/{MAX_ATTEMPTS}): {e}")
            if attempt >= MAX_ATTEMPTS:
                log.error(f"Max attempts ({MAX_ATTEMPTS}) reached. Giving up.")
                if quiet: log.setLevel(previous_level)
                return ("", 1)
            log.info(f"Retrying in {ATTEMPT_DELAY_SECONDS} seconds...")
            await asyncio.sleep(ATTEMPT_DELAY_SECONDS)