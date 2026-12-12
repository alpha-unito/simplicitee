import logging
import os

from simplicitee.commands.runtime.exec import execute_on_vm
from simplicitee.utils import get_logger, paths
from simplicitee.utils.configuration_file import ConfigManager
from simplicitee.utils.ssh import (
    create_ssh_command,
    decode_output,
    decode_ssh_returncode,
    execute_command,
    find_vm_process_cmd,
)

log = get_logger("simplicitee", level=logging.INFO)


async def teardown_vm(step_name, force=False):
    step_folder_path = paths.get_step_folder(step_name)
    if not os.path.exists(step_folder_path):
        log.error(f"Step folder does not exist: {step_folder_path}")
        return

    # load the configuration file
    conf_file_path = paths.get_step_config_file(step_name)
    mgr = ConfigManager(conf_file_path)
    cfg = mgr.load()
    ssh_config_path = cfg.remote_config.ssh_config_path
    remote_host = cfg.remote_config.ssh_hostname
    hardware_type = cfg.remote_config.hardware_type

    log.info("Tearing down VM")
    if force:
        log.info("Forcing power off")
        cmd = find_vm_process_cmd(
            step_name,
            cfg.remote_config.remote_home,
            cfg.remote_config.remote_hypervisor,
        )
        log.info(f"Executing command to find VM process: {cmd}")
        ssh_qemu_command = create_ssh_command(
            ssh_config_path, remote_host, cmd.split(" "), (None, None), test=False
        )
        process = await execute_command(ssh_qemu_command, stdin=False)
        stdout, stderr = await process.communicate()
        returncode = decode_ssh_returncode(ssh_qemu_command, process.returncode)
        out = decode_output(
            stdout,
            stderr,
            returncode,
            logger=log,
            success_msg="VM process found",
            failure_default_msg="Failed to find VM process",
        )
        if out[1]:
            log.info("Updating configuration file to clean the runtime status")
            cfg = mgr.update("runtime.vcpu", 0)
            cfg = mgr.update("runtime.memory", 0)
            cfg = mgr.update("runtime.ip_address", "")
            cfg = mgr.update("runtime.mac_address", "")
            cfg = mgr.update("runtime.fde", "")
            if hardware_type == "tdx":
                cfg = mgr.update("tdx.cid", 0)
            return

        pid = out[0].strip()
        log.info(f"Killing VM process (pid): {pid}")
        kill_cmd = kill_process_cmd(pid)
        ssh_kill_command = create_ssh_command(
            ssh_config_path, remote_host, kill_cmd.split(" "), (None, None), test=False
        )
        log.info(f"Executing command to kill VM process: {ssh_kill_command}")
        process = await execute_command(ssh_kill_command, stdin=False)
        stdout, stderr = await process.communicate()
        returncode = decode_ssh_returncode(ssh_kill_command, process.returncode)
        out = decode_output(
            stdout,
            stderr,
            returncode,
            logger=log,
            success_msg="VM process killed",
            failure_default_msg="Failed to kill VM process",
        )
        if out[1]:
            return
    else:
        out, returncode = await execute_on_vm(
            step_name, ["sudo", "shutdown", "-h", "now"], test=True
        )
        if returncode != 0:
            log.error("Failed to stop the VM.")
            return out, returncode
        log.info("Verifying that the VM is stopped")
        cmd = find_vm_process_cmd(
            step_name,
            cfg.remote_config.remote_home,
            cfg.remote_config.remote_hypervisor,
        )
        ssh_qemu_command = create_ssh_command(
            ssh_config_path, remote_host, cmd.split(" "), (None, None), test=False
        )
        process = await execute_command(ssh_qemu_command, stdin=False)
        stdout, stderr = await process.communicate()
        returncode = decode_ssh_returncode(ssh_qemu_command, process.returncode)
        out = decode_output(
            stdout,
            stderr,
            returncode,
            logger=None,
            success_msg="VM process found",
            failure_default_msg="Failed to find VM process",
        )
        if out[1] == 0:
            log.error(
                "VM is still running after shutdown command. Consider using --force option."
            )
            return out, 1
        log.info("VM stopped successfully")

    # update the configuration file to set the runtime status to stopped
    log.info("Updating configuration file to clean the runtime status")
    cfg = mgr.update("runtime.vcpu", 0)
    cfg = mgr.update("runtime.memory", 0)
    cfg = mgr.update("runtime.ip_address", "")
    cfg = mgr.update("runtime.mac_address", "")
    cfg = mgr.update("runtime.fde", "")
    if hardware_type == "tdx":
        cfg = mgr.update("tdx.cid", 0)
    return out, returncode


def kill_process_cmd(pid):
    return f"kill -9 {pid}"
