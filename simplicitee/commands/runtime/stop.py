import logging

from simplicitee.utils.configuration_file import *
from simplicitee import *
from simplicitee.commands.runtime.exec import execute_on_vm
from simplicitee.utils import get_logger
log = get_logger('simplicitee', level=logging.INFO)

async def teardown_vm(step_name):
    log.info("Tearing down VM")
    out, returncode = await execute_on_vm(step_name, ["sudo", "shutdown", "-h", "now"], test=True)
    if returncode != 0:
        log.error("Failed to stop the VM.")
        return out, returncode
    # check if the VM is actually stopped by trying to execute a simple command
    log.info("Verifying that the VM is stopped")
    out, returncode = await execute_on_vm(step_name, ["ls"], test=True, quiet=True)
    if returncode == 0:
        log.error("VM is still running after shutdown command.")
        return out, 1
    log.info("VM stopped successfully")

    # update the configuration file to set the runtime status to stopped
    log.info("Updating configuration file to clean the runtime status")
    step_folder_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name)
    conf_file_path = os.path.join(step_folder_path, SIMPLICITEE_STEP_CONF_FILENAME)
    mgr = ConfigManager(conf_file_path)
    cfg = mgr.load()
    hardware_type = cfg.remote_config.hardware_type
    cfg = mgr.load()
    cfg = mgr.update("runtime.vcpu", 0)
    cfg = mgr.update("runtime.memory", 0)
    cfg = mgr.update("runtime.ip_address", "")
    cfg = mgr.update("runtime.mac_address", "")
    if hardware_type == "tdx":
        cfg = mgr.update("tdx.cid", 0)
    return out, returncode

# async def test_command(step_name):
#     command = ['sh', '-c', 'echo dGVzdCAtZSAnL3RtcC9zdHJlYW1mbG93JyAmJiByZWFkbGluayAtZiAnL3RtcC9zdHJlYW1mbG93JyAyPiYx | base64 -d | sh']
#     command = ['sh', '-c', 'echo dGVzdCAtZSAnL3RtcC9zdHJlYW1mbG93JyAmJiByZWFkbGluayAtZiAnL3RtcC9zdHJlYW1mbG93JyAyPiYx | base64 -d | sh']
#     print(f"Testing command execution on VM... {command}")
#     return await execute_on_vm(step_name, command, test=True, quiet=False, stdin=False)