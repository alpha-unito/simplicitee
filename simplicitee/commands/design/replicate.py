import logging
import os

from simplicitee import *
from simplicitee.utils import get_logger
from simplicitee.utils.configuration_file import *
from simplicitee.utils.ssh import *

log = get_logger("simplicitee", level=logging.INFO)


async def replicate(step_name, nreplicas, local=False, remote=False):
    if not local and not remote:
        log.error("Please specify either --local or --remote for replication.")
        return

    # check that step folder exists
    step_folder_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name)
    if not os.path.exists(step_folder_path):
        log.error(f"Step folder does not exist: {step_folder_path}")
        return

    # load the configuration file
    conf_file_path = os.path.join(step_folder_path, SIMPLICITEE_STEP_CONF_FILENAME)
    mgr = ConfigManager(conf_file_path)
    cfg = mgr.load()

    # extract required configuration details
    ssh_config_path = cfg.remote_config.ssh_config_path
    remote_host = cfg.remote_config.ssh_hostname
    remote_home = cfg.remote_config.remote_home
    hardware_type = cfg.remote_config.hardware_type
    remote_step_folder = os.path.join(remote_home, step_name)

    if remote:
        for i in range(nreplicas):
            # Replicate on remote host
            i += 1
            log.info(
                f"Starting replica {i+1}/{nreplicas} for step '{step_name}' on remote host '{remote_host}'"
            )
            replica_remote_dest = os.path.join(remote_home, f"{step_name}_{i+1}")
            replica_command = f"cp -r {remote_step_folder} {replica_remote_dest}"
            ssh_qemu_command = create_ssh_command(
                ssh_config_path,
                remote_host,
                [replica_command],
                (None, None),
                test=False,
            )
            process = await execute_command(ssh_qemu_command, stdin=False)
            stdout, stderr = await process.communicate()
            returncode = decode_ssh_returncode(ssh_qemu_command, process.returncode)
            out = decode_output(
                stdout,
                stderr,
                returncode,
                logger=log,
                success_msg=f"Step copied {step_name}_{i+1}",
                failure_default_msg=f"Failed to copy step {step_name} on remote host {remote_host}",
            )
            if out[1]:
                return

            # Replicate locally as well
            log.info(
                f"Starting replica {i+1}/{nreplicas} for step '{step_name}' locally"
            )
            # Use rsync to preserve permissions and owners and exclude qcow2 images
            replica_local_dest = os.path.join(
                SIMPLICITEE_STEPS_FOLDER, f"{step_name}_{i+1}"
            )
            replica_command_local = [
                "sudo",
                "rsync",
                "-a",
                "--exclude=*.qcow2",
                f"{step_folder_path}/",
                replica_local_dest,
            ]
            execute_local_command(replica_command_local, logger=log)

            # Clean runtime in the configuration file of the replica
            replica_conf_file_path = os.path.join(
                replica_local_dest, SIMPLICITEE_STEP_CONF_FILENAME
            )
            replica_mgr = ConfigManager(replica_conf_file_path)
            replica_mgr.load()
            replica_mgr.update("runtime.vcpu", 0)
            replica_mgr.update("runtime.memory", 0)
            replica_mgr.update("runtime.ip_address", "")
            replica_mgr.update("runtime.mac_address", "")
            replica_mgr.update("runtime.fde", "")
            if hardware_type == "tdx":
                replica_mgr.update("tdx.cid", 0)
