import logging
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
        log.setLevel(logging.CRITICAL)
    # load the configuration file
    cfg = load_step_config(step_name)

    # hostname
    log.info(f"Inspecting VM hostname for step {step_name}")
    hostname, returncode = await execute_on_vm(step_name, ["hostname"], test=True)
    if returncode != 0:
        raise RemoteOperationError(
            f"Failed to inspect the VM hostname for step {step_name}."
        )
    # nproc
    log.info(f"Inspecting VM number of processors for step {step_name}")
    nproc, returncode = await execute_on_vm(step_name, ["nproc"], test=True)
    if returncode != 0:
        raise RemoteOperationError(
            f"Failed to inspect the VM number of processors for step {step_name}."
        )

    # memory in MB
    log.info(f"Inspecting VM memory in MB for step {step_name}")
    meminfo, returncode = await execute_on_vm(
        step_name, ["awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo"], test=True
    )
    if returncode != 0:
        raise RemoteOperationError(
            f"Failed to inspect the VM memory for step {step_name}."
        )

    # disk sizes in KB for configured disks and root (/)
    log.info(f"Inspecting VM disk sizes (KB) for step {step_name}")
    disks_map: dict[str, int] = {}

    # collect mount points from config (if present) and ensure root is included
    mount_points: set[str] = {"/"}
    if cfg.disks:
        for d in cfg.disks:
            # DiskEntry uses `mount_point` attribute
            mp = d.mount_point
            if mp:
                mount_points.add(mp)

    for mp in sorted(mount_points):
        # df with 1K block-size returns sizes in KB
        cmd = f"df --block-size=1K {mp} | awk 'NR==2 {{print $2}}'"
        out, returncode = await execute_on_vm(step_name, [cmd], test=True)
        if returncode != 0:
            log.error(
                f"Failed to inspect disk size for step {step_name} and mount point '{mp}'. Setting size to 0."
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

    # Create a json-like structure to hold the information
    vm_info: VMInfo = {
        "hostname": hostname.strip(),
        "nproc": int(nproc.strip()),
        "memory_mb": int(meminfo.strip()),
        "disks": disks_map,
    }
    log.info(f"VM Info: {vm_info}")
    return vm_info
