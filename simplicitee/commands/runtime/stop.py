import logging

from simplicitee.utils.configuration_file import *
from simplicitee.utils.ssh import *
from simplicitee import *
from simplicitee.commands.runtime.exec import execute_on_vm
from simplicitee.utils import get_logger
log = get_logger('simplicitee', level=logging.INFO)

async def teardown_vm(step_name, force=False):
    step_folder_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name)
    conf_file_path = os.path.join(step_folder_path, SIMPLICITEE_STEP_CONF_FILENAME)
    mgr = ConfigManager(conf_file_path)
    cfg = mgr.load()
    ssh_config_path = cfg.remote_config.ssh_config_path
    remote_host = cfg.remote_config.ssh_hostname

    log.info("Tearing down VM")
    out, returncode = await execute_on_vm(step_name, ["sudo", "shutdown", "-h", "now"], test=True)
    if returncode != 0:
        if force:
            log.warning("Failed to stop the VM gracefully, forcing power off")
            cmd = find_vm_process_cmd(step_name, cfg)
            log.info(f"Executing command to find VM process: {cmd}")
            ssh_qemu_command = create_ssh_command(ssh_config_path, remote_host, cmd.split(" "), (None, None), test=False)
            process = await execute_command(ssh_qemu_command, stdin=False)
            stdout, stderr = await process.communicate()
            returncode = decode_ssh_returncode(ssh_qemu_command, process.returncode)
            out = decode_output(stdout, stderr, returncode, logger=log, success_msg="VM process found", failure_default_msg="Failed to find VM process")
            if out[1]: return

            pid = out[0].strip()
            log.info(f"Killing VM process (pid): {pid}")
            kill_cmd = kill_process_cmd(pid)
            ssh_kill_command = create_ssh_command(ssh_config_path, remote_host, kill_cmd.split(" "), (None, None), test=False)
            log.info(f"Executing command to kill VM process: {ssh_kill_command}")
            process = await execute_command(ssh_kill_command, stdin=False)
            stdout, stderr = await process.communicate()
            returncode = decode_ssh_returncode(ssh_kill_command, process.returncode)
            out = decode_output(stdout, stderr, returncode, logger=log, success_msg="VM process killed", failure_default_msg="Failed to kill VM process")
            if out[1]: return
        else:
            log.error("Failed to stop the VM.")
            return out, returncode
    # check if the VM is actually stopped by trying to execute a simple command
    if not force:
        log.info("Verifying that the VM is stopped")
        out, returncode = await execute_on_vm(step_name, ["ls"], test=True, quiet=True)
        if returncode == 0:
            log.error("VM is still running after shutdown command.")
            return out, 1
        log.info("VM stopped successfully")

    # update the configuration file to set the runtime status to stopped
    log.info("Updating configuration file to clean the runtime status")
    hardware_type = cfg.remote_config.hardware_type
    cfg = mgr.load()
    cfg = mgr.update("runtime.vcpu", 0)
    cfg = mgr.update("runtime.memory", 0)
    cfg = mgr.update("runtime.ip_address", "")
    cfg = mgr.update("runtime.mac_address", "")
    if hardware_type == "tdx":
        cfg = mgr.update("tdx.cid", 0)
    return out, returncode


def find_vm_process_cmd(step_name, cfg):
    remote_home = cfg.remote_config.remote_home
    remote_hypervisor = cfg.remote_config.remote_hypervisor
    disk = os.path.join(remote_home, step_name, SIMPLICITEE_IMAGE_NAME)
    enc_disk = os.path.join(remote_home, step_name, SIMPLICITEE_ENC_IMAGE_NAME)
    find_command = f"pgrep -f '^{remote_hypervisor}.*file={disk}'"
    find_command += f" || pgrep -f '^{remote_hypervisor}.*file={enc_disk}'"
    log.info(f"Finding VM process with command: {find_command}")
    return find_command

def kill_process_cmd(pid):
    return f"kill -9 {pid}"

# async def test_command(step_name):
#     command = ['sh', '-c', 'echo dGVzdCAtZSAnL3RtcC9zdHJlYW1mbG93JyAmJiByZWFkbGluayAtZiAnL3RtcC9zdHJlYW1mbG93JyAyPiYx | base64 -d | sh']
#     command = ['sh', '-c', 'echo dGVzdCAtZSAnL3RtcC9zdHJlYW1mbG93JyAmJiByZWFkbGluayAtZiAnL3RtcC9zdHJlYW1mbG93JyAyPiYx | base64 -d | sh']
#     print(f"Testing command execution on VM... {command}")
#     return await execute_on_vm(step_name, command, test=True, quiet=False, stdin=False)