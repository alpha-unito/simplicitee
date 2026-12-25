import logging
import posixpath
from typing import TypedDict

from simplicitee.commands.runtime.exec import execute_on_vm
from simplicitee.utils import get_logger
from simplicitee.utils.configuration_file import load_step_config
from simplicitee.utils.exception import RemoteOperationError

log = get_logger("simplicitee", level=logging.INFO)


class VMInfo(TypedDict):
    hostname: str
    nproc: int
    memory_mb: int
    disks: dict[str, int]


async def inspect_vm(step_name: str, quiet: bool = True) -> VMInfo:
    if quiet:
        previous_level = log.level
        log.setLevel(logging.CRITICAL)
    try:
        cfg = load_step_config(step_name)

        probe_cmd = [
            "hostname",
            "&&",
            "nproc",
            "&&",
            "awk",
            "'/MemTotal/ {print int($2/1024)}'",
            "/proc/meminfo",
        ]
        log.info(f"Inspecting VM hardware resources for step {step_name}")
        out, returncode = await execute_on_vm(
            step_name, probe_cmd, test=True, decode_errs=False
        )
        if returncode != 0:
            raise RemoteOperationError(
                f"Failed to inspect the VM hardware resources for step {step_name}."
            )
        probe_lines = out.splitlines()
        if len(probe_lines) != 3:
            raise RemoteOperationError(
                f"Unexpected hardware probe output for step {step_name}: {out!r}"
            )
        hostname, nproc, meminfo = probe_lines

        # disk sizes in KB for configured disks and root (/)
        log.info(f"Inspecting VM disk sizes (KB) for step {step_name}")
        disks_map: dict[str, int] = {}

        # collect mount points from config (if present) and ensure root is included
        mount_points: set[str] = {
            posixpath.sep,
            *(d.mount_point for d in cfg.disks or () if d.mount_point),
        }

        for mp in sorted(mount_points):
            # df with 1K block-size returns sizes in KB
            cmd = f"df --block-size=1K {mp} | awk 'NR==2 {{print $2}}'"
            try:
                out, returncode = await execute_on_vm(
                    step_name, [cmd], test=True, max_attempts=1, decode_errs=False
                )
            except RemoteOperationError:
                returncode = 1
            if returncode != 0:
                log.error(
                    f"Failed to inspect disk size for step {step_name} and mount point '{mp}'. "
                    f"Setting size to 0."
                )
                disks_map[mp] = 0
                continue

            try:
                size_kb = int(out.strip())
            except ValueError:
                log.error(
                    f"Unexpected output while parsing disk size for step {step_name} "
                    f"and mount point '{mp}': {out!r}. Setting size to 0."
                )
                size_kb = 0
            disks_map[mp] = size_kb

        # Parse the fused hardware probe values
        try:
            parsed_nproc = int(nproc.strip())
            parsed_memory_mb = int(meminfo.strip())
        except ValueError as e:
            raise RemoteOperationError(
                f"Unexpected hardware probe output for step {step_name}: "
                f"hostname={hostname!r}, nproc={nproc!r}, meminfo={meminfo!r}"
            ) from e

        vm_info: VMInfo = {
            "hostname": hostname.strip(),
            "nproc": parsed_nproc,
            "memory_mb": parsed_memory_mb,
            "disks": disks_map,
        }
        log.info(f"VM Info: {vm_info}")
        return vm_info
    finally:
        if quiet:
            log.setLevel(previous_level)
