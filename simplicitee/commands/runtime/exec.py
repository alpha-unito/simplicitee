import asyncio
import logging
import os

from simplicitee.utils import get_logger, paths
from simplicitee.utils.configuration_file import ConfigManager
from simplicitee.utils.ssh import (
    create_ssh_command,
    decode_output,
    decode_ssh_returncode,
    execute_command,
)

log = get_logger("simplicitee", level=logging.INFO)

MAX_ATTEMPTS = 1000
ATTEMPT_DELAY_SECONDS = 4


def create_process(
    step_name, command, test=True, quiet=False, stdin=False, vm_user_ip=None
):
    # if quiet set logging level on None
    if quiet:
        log.setLevel(logging.CRITICAL)

    # check if the step folder and configuration file exist
    step_folder_path = paths.get_step_folder(step_name)
    if not os.path.exists(step_folder_path):
        log.error(f"Step folder does not exist: {step_folder_path}")
        raise FileNotFoundError(f"Step folder does not exist: {step_folder_path}")

    # load the configuration file
    conf_file_path = paths.get_step_config_file(step_name)
    mgr = ConfigManager(conf_file_path)
    cfg = mgr.load()

    ssh_config_path = cfg.remote_config.ssh_config_path
    remote_host = cfg.remote_config.ssh_hostname
    vm_ip = cfg.runtime.ip_address
    vm_username = cfg.vm.username

    # allow callers to override the target VM user/ip (used when runtime hasn't
    # been persisted yet or when caller wants to explicitly target a given IP)
    if vm_user_ip is None:
        target_user_ip = (vm_username, vm_ip)
    else:
        target_user_ip = vm_user_ip

    # create the SSH command
    ssh_cmd = create_ssh_command(
        ssh_config_path,
        remote_host,
        command,
        target_user_ip,
        test=test,
        control_path=f"/tmp/ssh-{step_name}",
    )
    return execute_command(ssh_cmd, stdin=stdin)


async def execute_on_vm(
    step_name,
    command,
    test=True,
    quiet=False,
    stdin=False,
    max_attempts=MAX_ATTEMPTS,
    vm_user_ip=None,
    decode_errs=True,
):
    # if quiet set logging level on None
    if quiet:
        previous_level = log.level
        log.setLevel(logging.CRITICAL)
    # quick early check for step folder (keep behaviour from before)
    step_folder_path = paths.get_step_folder(step_name)
    if not os.path.exists(step_folder_path):
        log.error(f"Step folder does not exist: {step_folder_path}")
        return

    attempt = 0
    delay = ATTEMPT_DELAY_SECONDS
    while attempt < MAX_ATTEMPTS:
        attempt += 1
        try:
            # create_process will construct the SSH command and return the coroutine from execute_command
            proc_coro = create_process(
                step_name,
                command,
                test=test,
                quiet=quiet,
                stdin=stdin,
                vm_user_ip=vm_user_ip,
            )
            log.info(f"Executing command {command}(attempt {attempt}/{MAX_ATTEMPTS})")
            process = await proc_coro
            stdout, stderr = await process.communicate()
            # decode returncode — pass the remote `command` (not the internal ssh wrapper)
            returncode = decode_ssh_returncode(command, process.returncode)
            out = decode_output(
                stdout,
                stderr,
                returncode,
                logger=None,
                success_msg="Command executed successfully",
                failure_default_msg="Unknown error during command execution.",
                decode_errs=decode_errs,
            )
            # log.error(f"##### Command output: {out[0]}, return code: {out[1]}")
            if out[1] == 0:
                if out[0]:
                    log.info(out[0])
                    if quiet:
                        log.setLevel(previous_level)
            else:
                if decode_errs:
                    log.warning(
                        f"Waiting {delay} seconds for retry {command} in VM {step_name}"
                    )
                    await asyncio.sleep(delay)
                    delay = delay + delay / 2
                    continue
            return out
        except (TimeoutError, OSError, ValueError) as e:
            log.error(
                f"Exception during command execution {command} in VM {step_name} (attempt {attempt}/{MAX_ATTEMPTS}): {e}"
            )
            await asyncio.sleep(delay)
