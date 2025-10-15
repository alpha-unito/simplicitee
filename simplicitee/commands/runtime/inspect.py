import logging

from simplicitee.commands.runtime.exec import execute_on_vm
from simplicitee.utils import get_logger
log = get_logger('simplicitee', level=logging.INFO)

async def inspect_vm(step_name):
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
    meminfo, returncode = await execute_on_vm(step_name, ["awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo"], test=True)
    if returncode != 0:
        log.error("Failed to inspect the VM memory.")
        return meminfo, returncode

    # main disk size in MB
    log.info("Inspecting VM disk size in MB")
    diskinfo, returncode = await execute_on_vm(step_name, ["df --block-size=1M / | awk 'NR==2 {print $2}'"], test=True)
    if returncode != 0:
        log.error("Failed to inspect the VM disk size.")
        return diskinfo, returncode

    # Create a json-like structure to hold the information
    vm_info = {
        "hostname": hostname.strip(),
        "nproc": int(nproc.strip()),
        "memory_mb": int(meminfo.strip()),
        "disk_size": int(diskinfo.strip())
    }
    log.info(f"VM Info: {vm_info}")
    return vm_info