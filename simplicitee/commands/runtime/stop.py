import logging

from simplicitee.commands.runtime.exec import execute_on_vm
from simplicitee.utils import get_logger, paths
from simplicitee.utils.configuration_file import (
    ConfigManager,
    reset_runtime_config,
)
from simplicitee.utils.exception import RemoteOperationError
from simplicitee.utils.ssh import (
    create_ssh_command,
    get_vm_process_id,
    run_ssh,
)

log = get_logger("simplicitee", level=logging.INFO)


async def teardown_vm(step_name: str, force: bool = False) -> None:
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
        pid = await get_vm_process_id(
            step_name,
            cfg.remote_config.remote_home,
            cfg.remote_config.remote_hypervisor,
            ssh_config_path,
            remote_host,
            test=False,
            logger=log,
        )
        if pid is None:
            log.info("No VM process found; cleaning runtime status")
            reset_runtime_config(mgr, hardware_type)
            return
        log.info(f"Killing VM process (pid): {pid}")
        kill_cmd = kill_process_cmd(pid)
        ssh_kill_command = create_ssh_command(
            ssh_config_path, remote_host, kill_cmd.split(" "), (None, None), test=False
        )
        log.info(f"Executing command to kill VM process: {ssh_kill_command}")
        _, returncode = await run_ssh(
            ssh_kill_command,
            logger=log,
        )
        if returncode:
            raise RemoteOperationError("Failed to kill the VM process.")
        log.info("VM process killed")
    else:
        _, returncode = await execute_on_vm(
            step_name,
            ["sudo", "shutdown", "-h", "now"],
            test=True,
            max_attempts=1,
            decode_errs=False,
        )
        if returncode not in (0, 255):
            # Exit 255 occurs when the host powers off mid-shutdown.
            raise RemoteOperationError(
                f"Failed to stop the VM (shutdown exited {returncode})"
            )
        log.info("Verifying that the VM is stopped")
        pid = await get_vm_process_id(
            step_name,
            cfg.remote_config.remote_home,
            cfg.remote_config.remote_hypervisor,
            ssh_config_path,
            remote_host,
            test=False,
            logger=log,
        )
        if pid is not None:
            raise RemoteOperationError(
                "VM is still running after shutdown command. Consider using --force option."
            )
        log.info("VM stopped successfully")

    # update the configuration file to set the runtime status to stopped
    log.info("Updating configuration file to clean the runtime status")
    reset_runtime_config(mgr, hardware_type)


def kill_process_cmd(pid: str) -> str:
    return f"kill -9 {pid}"
