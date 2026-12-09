import logging
import os

from simplicitee import *
from simplicitee.commands.runtime.exec import execute_on_vm
from simplicitee.utils import get_logger
from simplicitee.utils.configuration_file import ConfigManager

log = get_logger("simplicitee", level=logging.INFO)


async def inspect_vm(step_name, quiet=True):
    if quiet:
        log.setLevel(logging.CRITICAL)
    # check if the step folder and configuration file exist
    step_folder_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name)
    if not os.path.exists(step_folder_path):
        log.error(f"Step folder does not exist: {step_folder_path}")
        return

    # load the configuration file
    conf_file_path = os.path.join(step_folder_path, SIMPLICITEE_STEP_CONF_FILENAME)
    mgr = ConfigManager(conf_file_path)
    cfg = mgr.load()

    # hostname
    log.info("Inspecting VM hostname")
    hostname, returncode = await execute_on_vm(step_name, ["hostname"], test=True)
    if returncode != 0:
        log.error("Failed to inspect the VM hostname.")
        return hostname, returncode
    # nproc
    log.info("Inspecting VM number of processors")
    nproc, returncode = await execute_on_vm(step_name, ["nproc"], test=True)
    if returncode != 0:
        log.error("Failed to inspect the VM number of processors.")
        return nproc, returncode

    # memory in MB
    log.info("Inspecting VM memory in MB")
    meminfo, returncode = await execute_on_vm(
        step_name, ["awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo"], test=True
    )
    if returncode != 0:
        log.error("Failed to inspect the VM memory.")
        return meminfo, returncode

    # disk sizes in KB for configured disks and root (/)
    log.info("Inspecting VM disk sizes (KB)")
    disks_map = {}

    # collect mount points from config (if present) and ensure root is included
    mount_points = set()
    mount_points.add("/")
    if getattr(cfg, "disks", None):
        for d in cfg.disks:
            # DiskEntry uses `mount_point` attribute
            try:
                mp = d.mount_point
            except AttributeError:
                # be defensive in case cfg.disks entries are plain dicts
                mp = d.get("mount_point") if isinstance(d, dict) else None
            if mp:
                mount_points.add(mp)

    for mp in sorted(mount_points):
        # df with 1K block-size returns sizes in KB
        cmd = f"df --block-size=1K {mp} | awk 'NR==2 {{print $2}}'"
        out, returncode = await execute_on_vm(step_name, [cmd], test=True)
        if returncode != 0:
            log.error(
                f"Failed to inspect disk size for mount point '{mp}'. Setting size to 0."
            )
            disks_map[mp] = 0
            continue

        try:
            size_kb = int(out.strip())
        except ValueError:
            log.error(
                f"Unexpected output while parsing disk size for '{mp}': {out!r}. Setting size to 0."
            )
            size_kb = 0
        disks_map[mp] = size_kb

    # Create a json-like structure to hold the information
    vm_info = {
        "hostname": hostname.strip(),
        "nproc": int(nproc.strip()),
        "memory_mb": int(meminfo.strip()),
        "disks": disks_map,
    }
    log.info(f"VM Info: {vm_info}")
    return vm_info
