import logging
import os
import subprocess

from simplicitee.utils import get_logger, paths
from simplicitee.utils.configuration_file import (
    ConfigManager,
    load_step_config,
    reset_runtime_config,
)
from simplicitee.utils.exception import RemoteOperationError, ValidationError
from simplicitee.utils.ssh import (
    create_ssh_command,
    execute_local_command,
    run_ssh,
)

log = get_logger("simplicitee", level=logging.INFO)


async def replicate(
    step_name: str, nreplicas: int, local: bool = False, remote: bool = False
) -> None:
    if not local and not remote:
        raise ValidationError(
            "Please specify either --local or --remote for replication."
        )
    step_folder_path = paths.get_step_folder(step_name)

    # load the configuration file
    cfg = load_step_config(step_name)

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
            _, returncode = await run_ssh(
                ssh_qemu_command,
                logger=log,
            )
            if returncode:
                raise RemoteOperationError(
                    f"Failed to copy step {step_name} on remote host {remote_host}"
                )
            log.info(f"Step {step_name}_{i+1} copied on remote host {remote_host}")

            # Replicate locally as well
            log.info(
                f"Starting replica {i+1}/{nreplicas} for step '{step_name}' locally"
            )
            # Use rsync to preserve permissions and owners and exclude qcow2 images
            replica_local_dest = paths.get_step_folder(f"{step_name}_{i+1}")
            replica_command_local = [
                "sudo",
                "rsync",
                "-a",
                "--exclude=*.qcow2",
                f"{step_folder_path}/",
                replica_local_dest,
            ]
            try:
                execute_local_command(replica_command_local, logger=log)
            except subprocess.CalledProcessError as e:
                raise RemoteOperationError(
                    f"Failed to replicate step {step_name}_{i+1} locally: {e}"
                ) from e
            except FileNotFoundError as e:
                raise RemoteOperationError(
                    f"Missing local tool required to replicate step {step_name}_{i+1} locally "
                    f"(is rsync installed?): {e}"
                ) from e
            except PermissionError as e:
                raise RemoteOperationError(
                    f"Permission denied while replicating step {step_name}_{i+1} locally: {e}"
                ) from e

            # Clean runtime in the configuration file of the replica
            replica_conf_file_path = paths.get_step_config_file(f"{step_name}_{i+1}")
            replica_mgr = ConfigManager(replica_conf_file_path)
            replica_mgr.load()
            reset_runtime_config(replica_mgr, hardware_type)
