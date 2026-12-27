import asyncio
import logging
import os

from simplicitee import (
    STEE_DIRECT_INITRD,
    STEE_DIRECT_KERNEL,
    STEE_ENC_DIRECT_INITRD,
    STEE_ENC_DIRECT_KERNEL,
    STEE_ENC_IMAGE_NAME,
    STEE_IMAGE_NAME,
    STEE_INTEG_DIRECT_INITRD,
    STEE_INTEG_DIRECT_KERNEL,
    STEE_INTEG_IMAGE_NAME,
    STEE_OVMF_NAME,
)
from simplicitee.utils import get_logger, paths
from simplicitee.utils.configuration_file import load_step_config
from simplicitee.utils.exception import (
    ConfigurationError,
    LocalFileError,
    RemoteOperationError,
    ValidationError,
)
from simplicitee.utils.ssh import (
    create_ssh_command,
    run_remote_copy,
    run_ssh,
)

log = get_logger("simplicitee", level=logging.INFO)


def _get_src_dst_pair(
    src_folder: str,
    dst_folder: str,
    basename: str,
) -> tuple[str, str]:
    src_path = os.path.join(src_folder, basename)
    if not os.path.exists(src_path):
        raise LocalFileError(f"File does not exist: {src_path}")
    return (
        src_path,
        os.path.join(dst_folder, basename),
    )


async def _copy(
    local_path: str,
    remote_path: str,
    ssh_config_path: str,
    ssh_hostname: str,
    copy_tool: str,
) -> None:
    """Copy a single local artifact to its remote destination."""
    _, returncode = await run_remote_copy(
        local_path,
        remote_path,
        ssh_config_path=ssh_config_path,
        ssh_hostname=ssh_hostname,
        copy_tool=copy_tool,
        vm_user_ip=(None, None),
        test=False,
        logger=log,
    )
    if returncode:
        raise RemoteOperationError(f"Failed to copy {local_path} to {remote_path}")
    log.info(f"File {local_path} copied successfully in {remote_path}.")


async def move(
    step_name: str,
    copy_tool: str = "scp",
    plain_image: bool = False,
    enc_image: bool = False,
    integ_image: bool = False,
    disks: bool = False,
) -> None:
    if not plain_image and not enc_image and not integ_image and not disks:
        raise ValidationError(
            "At least one of plain_image, enc_image, integ_image, or disks must be moved."
        )

    if (copy_tool or "scp").lower() not in {"scp", "rsync"}:
        raise ValidationError(
            f"Unsupported copy tool: {copy_tool}. Supported: scp, rsync"
        )

    cfg = load_step_config(step_name)
    ssh_config_path = cfg.remote_config.ssh_config_path
    ssh_hostname = cfg.remote_config.ssh_hostname
    step_folder_path = paths.get_step_folder(step_name)
    remote_step_folder = os.path.join(cfg.remote_config.remote_home, step_name)

    src_dst_pairs: list[tuple[str, str]] = []
    if enc_image or plain_image or integ_image:
        src_dst_pairs.append(
            _get_src_dst_pair(step_folder_path, remote_step_folder, STEE_OVMF_NAME)
        )
    if enc_image:
        if not cfg.vm.luksUUID:
            raise ConfigurationError(
                "LUKS UUID for root disk is not set in the configuration. Cannot move encrypted image."
            )
        src_dst_pairs.extend(
            [
                _get_src_dst_pair(
                    step_folder_path, remote_step_folder, STEE_ENC_IMAGE_NAME
                ),
                _get_src_dst_pair(
                    step_folder_path, remote_step_folder, STEE_ENC_DIRECT_KERNEL
                ),
                _get_src_dst_pair(
                    step_folder_path, remote_step_folder, STEE_ENC_DIRECT_INITRD
                ),
            ]
        )
    if integ_image:
        if not cfg.vm.luksUUID_integrity:
            raise ConfigurationError(
                "LUKS UUID for integrity-protected root disk is not set in the configuration. "
                "Cannot move integrity-protected image."
            )
        src_dst_pairs.extend(
            [
                _get_src_dst_pair(
                    step_folder_path, remote_step_folder, STEE_INTEG_IMAGE_NAME
                ),
                _get_src_dst_pair(
                    step_folder_path, remote_step_folder, STEE_INTEG_DIRECT_KERNEL
                ),
                _get_src_dst_pair(
                    step_folder_path, remote_step_folder, STEE_INTEG_DIRECT_INITRD
                ),
            ]
        )
    if plain_image:
        src_dst_pairs.extend(
            [
                _get_src_dst_pair(
                    step_folder_path, remote_step_folder, STEE_IMAGE_NAME
                ),
                _get_src_dst_pair(
                    step_folder_path, remote_step_folder, STEE_DIRECT_KERNEL
                ),
                _get_src_dst_pair(
                    step_folder_path, remote_step_folder, STEE_DIRECT_INITRD
                ),
            ]
        )
    if cfg.disks and disks:
        src_dst_pairs.extend(
            [
                _get_src_dst_pair(
                    step_folder_path, remote_step_folder, disk_entry.name + ".qcow2"
                )
                for disk_entry in cfg.disks
            ]
        )

    # create the remote directory for the step
    log.info(f"Creating step directory in the remote location: {remote_step_folder}")
    _, returncode = await run_ssh(
        create_ssh_command(
            ssh_config_path,
            ssh_hostname,
            ["mkdir", "-p", remote_step_folder],
            (None, None),
            test=True,
        ),
        logger=log,
    )
    if returncode:
        raise RemoteOperationError(
            f"Failed to create remote directory: {remote_step_folder}"
        )
    log.info(f"Remote directory {remote_step_folder} created successfully.")

    # copy the selected artifacts to the remote location (concurrently)
    if src_dst_pairs:
        for result in await asyncio.gather(
            *(
                _copy(src, dst, ssh_config_path, ssh_hostname, copy_tool)
                for src, dst in src_dst_pairs
            ),
            return_exceptions=True,
        ):
            if isinstance(result, Exception):
                raise result
