import logging
import os
from dataclasses import dataclass

from simplicitee.utils import get_logger, paths
from simplicitee.utils.configuration_file import ConfigManager, Runtime
from simplicitee.utils.ssh import (
    create_ssh_command,
    find_vm_process_cmd,
    run_ssh,
)

log = get_logger("simplicitee", level=logging.INFO)


@dataclass
class StepStatus:
    """Status and runtime info for a single step."""

    status: str
    runtime: Runtime | None


async def status(sn: str | None = None, check_remote: bool = False) -> None:
    steps_status: dict[str, str | StepStatus] = {}
    if not os.path.exists(paths.get_steps_folder()):
        log.info("No steps folder found.")
        return
    for step_name in os.listdir(paths.get_steps_folder()):
        if sn and step_name != sn:
            continue
        step_folder_path = paths.get_step_folder(step_name)
        if not os.path.isdir(step_folder_path):
            continue
        conf_file_path = paths.get_step_config_file(step_name)
        if not os.path.exists(conf_file_path):
            log.warning(f"No configuration file found for step: {step_name}")
            steps_status[step_name] = "no configuration file"
            continue
        mgr = ConfigManager(conf_file_path)
        cfg = mgr.load()
        runtime = cfg.runtime

        # Default status
        status_str = "not running"

        # If remote check requested, try to find a running VM process on the remote host
        if check_remote:
            pid_found = None
            log.info(f"Checking remote status for step: {step_name}")
            ssh_config_path = cfg.remote_config.ssh_config_path
            remote_host = cfg.remote_config.ssh_hostname
            cmd = find_vm_process_cmd(
                step_name,
                cfg.remote_config.remote_home,
                cfg.remote_config.remote_hypervisor,
            )
            ssh_command = create_ssh_command(
                ssh_config_path, remote_host, cmd.split(" "), (None, None), test=True
            )
            result, returncode = await run_ssh(
                ssh_command,
                logger=None,
                success_msg="VM process found",
                failure_default_msg="Failed to find VM process",
            )
            pid_found = bool(returncode == 0 and result.strip())

            # if locally considered not running
            if runtime.vcpu == 0:
                if pid_found is True:
                    status_str = "broken run"
                else:
                    status_str = "not running"
            # if locally considered running
            else:
                if pid_found is True:
                    status_str = "running"
                else:
                    status_str = "broken run"
        else:
            if runtime.vcpu != 0:
                status_str = "running"
        # Store runtime and status together. Keep runtime as the loaded model
        steps_status[step_name] = StepStatus(status=status_str, runtime=runtime)
    log_status(steps_status)


def log_status(steps_status: dict[str, str | StepStatus]) -> None:
    if not steps_status:
        log.info("No step is running at the moment.")
        return
    log.info("Running steps status:")
    for step_name, info in steps_status.items():
        if not isinstance(info, StepStatus):
            # A plain status message for steps without a configuration file.
            log.info(f"  - {step_name}: {info}")
            continue

        status = info.status
        runtime = info.runtime

        # show runtime properties in the log when status == 'running'
        if status == "running":
            if runtime is None:
                log.info(f"  - {step_name}: running")
            else:
                vcpu = runtime.vcpu
                memory = runtime.memory
                ip = runtime.ip_address
                mac = runtime.mac_address
                log.info(
                    f"  - {step_name}: running (vcpu={vcpu}, memory={memory}, ip={ip}, mac={mac})"
                )
        elif status == "broken run":
            log.info(
                f"  - {step_name}: {status}. Consider tearing down the VM with 'stee stop --force {step_name}'"
            )
        else:
            log.info(f"  - {step_name}: {status}")
