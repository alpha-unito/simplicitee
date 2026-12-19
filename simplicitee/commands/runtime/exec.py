import asyncio
import logging
from collections.abc import Sequence

from simplicitee.utils import get_logger
from simplicitee.utils.configuration_file import load_step_config
from simplicitee.utils.ssh import (
    create_ssh_command,
    decode_output,
    decode_ssh_returncode,
    execute_command,
)

log = get_logger("simplicitee", level=logging.INFO)

MAX_ATTEMPTS = 1000
ATTEMPT_DELAY_SECONDS = 4


async def create_process(
    step_name: str,
    command: Sequence[str],
    test: bool = True,
    quiet: bool = False,
    stdin: bool = False,
    vm_user_ip: tuple[str | None, str | None] | None = None,
) -> asyncio.subprocess.Process:
    # if quiet set logging level on None
    if quiet:
        log.setLevel(logging.CRITICAL)

    # load the configuration file
    cfg = load_step_config(step_name)

    ssh_config_path = cfg.remote_config.ssh_config_path
    remote_host = cfg.remote_config.ssh_hostname

    # allow callers to override the target VM user/ip (used when runtime hasn't
    # been persisted yet or when caller wants to explicitly target a given IP)
    target_user_ip: tuple[str | None, str | None] = (
        (cfg.vm.username, cfg.runtime.ip_address) if vm_user_ip is None else vm_user_ip
    )

    # create the SSH command
    ssh_cmd = create_ssh_command(
        ssh_config_path,
        remote_host,
        command,
        target_user_ip,
        test=test,
        control_path=f"/tmp/ssh-{step_name}",
    )
    return await execute_command(ssh_cmd, stdin=stdin)


async def execute_on_vm(
    step_name: str,
    command: Sequence[str],
    test: bool = True,
    quiet: bool = False,
    stdin: bool = False,
    max_attempts: int = MAX_ATTEMPTS,
    vm_user_ip: tuple[str | None, str | None] | None = None,
    decode_errs: bool = True,
) -> tuple[str, int]:
    # if quiet set logging level on None
    if quiet:
        previous_level = log.level
        log.setLevel(logging.CRITICAL)

    attempt = 0
    delay: float = ATTEMPT_DELAY_SECONDS
    while attempt < max_attempts:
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
    return "", 1
