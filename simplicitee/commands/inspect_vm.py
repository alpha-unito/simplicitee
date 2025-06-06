from simplicitee.commands.teardown_vm import execute_on_vm

async def inspect_vm(step_name):
    hostname, _ = await execute_on_vm(step_name, ["hostname"], test=True)
    nproc, _ = await execute_on_vm(step_name, ["nproc"], test=True)
    meminfo, _ = await execute_on_vm(step_name, ["awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo"], test=True)
    diskinfo, _ = await execute_on_vm(step_name, ["df --block-size=1M / | awk 'NR==2 {print $2}'"], test=True)
    # Create a json-like structure to hold the information
    vm_info = {
        "hostname": hostname.strip(),
        "nproc": int(nproc.strip()),
        "memory_mb": int(meminfo.strip()),
        "disk_size": int(diskinfo.strip())
    }
    return vm_info