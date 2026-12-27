import logging
import os

from simplicitee.utils import get_logger, paths
from simplicitee.utils.configuration_file import (
    ConfigManager,
    load_step_config,
    reset_runtime_config,
)
from simplicitee.utils.exception import RemoteOperationError
from simplicitee.utils.paths import require_tools
from simplicitee.utils.ssh import (
    create_ssh_command,
    execute_local_command,
    run_ssh,
)

log = get_logger("simplicitee", level=logging.INFO)


async def replicate(step_name: str, nreplicas: int) -> None:
    # External tool required for local replication.
    require_tools("rsync")

    # load the configuration file
    cfg = load_step_config(step_name)

    # extract required configuration details
    remote_host = cfg.remote_config.ssh_hostname
    remote_home = cfg.remote_config.remote_home

    for i in range(nreplicas):
        # Replicate on remote host
        i += 1
        log.info(
            f"Starting replica {i+1}/{nreplicas} for step '{step_name}' on remote host '{remote_host}'"
        )
        _, returncode = await run_ssh(
            create_ssh_command(
                ssh_config_path=cfg.remote_config.ssh_config_path,
                ssh_config_host=remote_host,
                command=[
                    "cp",
                    "-r",
                    os.path.join(remote_home, step_name),
                    os.path.join(remote_home, f"{step_name}_{i + 1}"),
                ],
                vm_user_ip=(None, None),
                test=False,
            ),
            logger=log,
        )
        if returncode:
            raise RemoteOperationError(
                f"Failed to copy step {step_name} on remote host {remote_host}"
            )
        log.info(f"Step {step_name}_{i+1} copied on remote host {remote_host}")

        # Replicate locally as well
        log.info(f"Starting replica {i+1}/{nreplicas} for step '{step_name}' locally")
        # Use rsync to preserve permissions and owners and exclude qcow2 images
        execute_local_command(
            [
                "rsync",
                "-a",
                "--exclude=*.qcow2",
                f"{paths.get_step_folder(step_name)}/",
                paths.get_step_folder(f"{step_name}_{i+1}"),
            ],
            logger=log,
        )

        # Clean runtime in the configuration file of the replica
        replica_mgr = ConfigManager(paths.get_step_config_file(f"{step_name}_{i+1}"))
        replica_mgr.load()
        reset_runtime_config(replica_mgr, cfg.remote_config.hardware_type)
