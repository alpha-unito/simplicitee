import asyncio
import logging
from collections.abc import Sequence

from simplicitee.utils import get_logger
from simplicitee.utils.configuration_file import load_step_config
from simplicitee.utils.exception import RemoteOperationError
from simplicitee.utils.ssh import (
    create_ssh_command,
    decode_output,
    decode_ssh_returncode,
    execute_command,
)

log = get_logger("simplicitee", level=logging.INFO)

MAX_ATTEMPTS = 1000
ATTEMPT_DELAY_SECONDS = 4
MAX_DELAY_SECONDS = 60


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
        previous_level = log.level
        log.setLevel(logging.CRITICAL)

    try:
        # load the configuration file
        cfg = load_step_config(step_name)

        # allow callers to override the target VM user/ip (used when runtime hasn't
        # been persisted yet or when caller wants to explicitly target a given IP)
        target_user_ip: tuple[str | None, str | None] = (
            (cfg.vm.username, cfg.runtime.ip_address)
            if vm_user_ip is None
            else vm_user_ip
        )

        # create the SSH command
        ssh_cmd = create_ssh_command(
            cfg.remote_config.ssh_config_path,
            cfg.remote_config.ssh_hostname,
            command,
            target_user_ip,
            test=test,
            control_path=f"/tmp/ssh-{step_name}",
        )
        return await execute_command(ssh_cmd, stdin=stdin)
    finally:
        if quiet:
            log.setLevel(previous_level)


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
    if max_attempts <= 0:
        raise ValueError(f"max_attempts must be positive, got {max_attempts}")

    # if quiet set logging level on None
    if quiet:
        previous_level = log.level
        log.setLevel(logging.CRITICAL)

    try:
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
                log.info(
                    f"Executing command {command}(attempt {attempt}/{max_attempts})"
                )
                process = await proc_coro
                stdout, stderr = await process.communicate()
                result, returncode = decode_output(
                    stdout=stdout,
                    stderr=stderr,
                    returncode=decode_ssh_returncode(command, process.returncode),
                    logger=None,
                    decode_errs=decode_errs,
                )
                if returncode == 0:
                    log.info(
                        f"Command {command} executed successfully in VM {step_name}"
                    )
                    if result:
                        log.info(result)
                else:
                    if decode_errs:
                        log.warning(
                            f"Waiting {delay} seconds for retry {command} in VM {step_name}"
                        )
                        await asyncio.sleep(delay)
                        delay = min(delay + delay / 2, MAX_DELAY_SECONDS)
                        continue
                return result, returncode
            except (TimeoutError, OSError, ValueError) as e:
                log.error(
                    f"Exception during command execution {command} in VM "
                    f"{step_name} (attempt {attempt}/{max_attempts}): {e}"
                )
                await asyncio.sleep(delay)
        raise RemoteOperationError(
            f"Command {command} failed after {max_attempts} attempts in VM {step_name}"
        )
    finally:
        if quiet:
            log.setLevel(previous_level)
