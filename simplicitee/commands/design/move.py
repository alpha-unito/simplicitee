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
from simplicitee.utils.configuration_file import Config, load_step_config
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


async def _copy_remote(
    local_path: str,
    remote_path: str,
    cfg: Config,
    copy_tool: str,
) -> None:
    if not os.path.exists(local_path):
        raise LocalFileError(f"File does not exist: {local_path}")
    _, returncode = await run_remote_copy(
        local_path,
        remote_path,
        ssh_config_path=cfg.remote_config.ssh_config_path,
        ssh_hostname=cfg.remote_config.ssh_hostname,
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

    step_folder_path = paths.get_step_folder(step_name)

    # load the configuration file
    cfg = load_step_config(step_name)

    ovmf_file_path = os.path.join(step_folder_path, STEE_OVMF_NAME)

    image_file_path = os.path.join(step_folder_path, STEE_IMAGE_NAME)
    kernel_path = os.path.join(step_folder_path, STEE_DIRECT_KERNEL)
    initrd_path = os.path.join(step_folder_path, STEE_DIRECT_INITRD)

    enc_image_file_path = os.path.join(step_folder_path, STEE_ENC_IMAGE_NAME)
    enc_kernel_path = os.path.join(step_folder_path, STEE_ENC_DIRECT_KERNEL)
    enc_initrd_path = os.path.join(step_folder_path, STEE_ENC_DIRECT_INITRD)

    integ_image_file_path = os.path.join(step_folder_path, STEE_INTEG_IMAGE_NAME)
    integ_kernel_path = os.path.join(step_folder_path, STEE_INTEG_DIRECT_KERNEL)
    integ_initrd_path = os.path.join(step_folder_path, STEE_INTEG_DIRECT_INITRD)

    remote_step_folder = os.path.join(cfg.remote_config.remote_home, step_name)
    remote_step_ovmf = os.path.join(remote_step_folder, STEE_OVMF_NAME)

    remote_step_image = os.path.join(remote_step_folder, STEE_IMAGE_NAME)
    remote_step_kernel = os.path.join(remote_step_folder, STEE_DIRECT_KERNEL)
    remote_step_initrd = os.path.join(remote_step_folder, STEE_DIRECT_INITRD)

    remote_step_enc_image = os.path.join(remote_step_folder, STEE_ENC_IMAGE_NAME)
    remote_step_enc_kernel = os.path.join(remote_step_folder, STEE_ENC_DIRECT_KERNEL)
    remote_step_enc_initrd = os.path.join(remote_step_folder, STEE_ENC_DIRECT_INITRD)

    remote_step_integ_image = os.path.join(remote_step_folder, STEE_INTEG_IMAGE_NAME)
    remote_step_integ_kernel = os.path.join(
        remote_step_folder, STEE_INTEG_DIRECT_KERNEL
    )
    remote_step_integ_initrd = os.path.join(
        remote_step_folder, STEE_INTEG_DIRECT_INITRD
    )

    # create the remote directory for the step
    log.info(f"Creating step directory in the remote location: {remote_step_folder}")
    ssh_command = create_ssh_command(
        cfg.remote_config.ssh_config_path,
        cfg.remote_config.ssh_hostname,
        ["mkdir", "-p", remote_step_folder],
        (None, None),
        test=True,
    )
    _, returncode = await run_ssh(
        ssh_command,
        logger=log,
    )
    if returncode:
        raise RemoteOperationError(
            f"Failed to create remote directory: {remote_step_folder}"
        )
    log.info(f"Remote directory {remote_step_folder} created successfully.")

    # in any case move the OVMF file
    if enc_image or plain_image or integ_image:
        log.info(f"Copying OVMF file to the remote location: {remote_step_ovmf}")
        await _copy_remote(ovmf_file_path, remote_step_ovmf, cfg, copy_tool)

    # if plain_image is True, move the plain image
    if plain_image:
        # copy the image, kernel, and initrd to the remote location
        log.info(f"Copying image file to the remote location: {remote_step_image}")
        await _copy_remote(image_file_path, remote_step_image, cfg, copy_tool)
        log.info(f"Copying kernel file to the remote location: {remote_step_kernel}")
        await _copy_remote(kernel_path, remote_step_kernel, cfg, copy_tool)
        log.info(f"Copying initrd file to the remote location: {remote_step_initrd}")
        await _copy_remote(initrd_path, remote_step_initrd, cfg, copy_tool)

    # if enc_image is True, move the encrypted image, kernel and initrd
    if enc_image:
        if not cfg.vm.luksUUID:
            raise ConfigurationError(
                "LUKS UUID for root disk is not set in the configuration. Cannot move encrypted image."
            )
        # copy the encrypted image, kernel, and initrd to the remote location
        log.info(
            f"Copying encrypted image file to the remote location: {remote_step_enc_image}"
        )
        await _copy_remote(enc_image_file_path, remote_step_enc_image, cfg, copy_tool)
        log.info(
            f"Copying encrypted kernel file to the remote location: {remote_step_enc_kernel}"
        )
        await _copy_remote(enc_kernel_path, remote_step_enc_kernel, cfg, copy_tool)
        log.info(
            f"Copying encrypted initrd file to the remote location: {remote_step_enc_initrd}"
        )
        await _copy_remote(enc_initrd_path, remote_step_enc_initrd, cfg, copy_tool)

    # if integ_image is True, move the integrity-protected image, kernel and initrd
    if integ_image:
        if not cfg.vm.luksUUID_integrity:
            raise ConfigurationError(
                "LUKS UUID for integrity-protected root disk is not set in the configuration. Cannot move integrity-protected image."
            )
        # copy the integrity-protected image, kernel, and initrd to the remote location
        log.info(
            f"Copying integrity-protected image file to the remote location: {remote_step_integ_image}"
        )
        await _copy_remote(
            integ_image_file_path, remote_step_integ_image, cfg, copy_tool
        )
        log.info(
            f"Copying integrity-protected kernel file to the remote location: {remote_step_integ_kernel}"
        )
        await _copy_remote(integ_kernel_path, remote_step_integ_kernel, cfg, copy_tool)
        log.info(
            f"Copying integrity-protected initrd file to the remote location: {remote_step_integ_initrd}"
        )
        await _copy_remote(integ_initrd_path, remote_step_integ_initrd, cfg, copy_tool)

    # move the disks if any
    if cfg.disks and disks:
        for disk_entry in cfg.disks:
            disk_path = os.path.join(step_folder_path, disk_entry.name + ".qcow2")
            remote_disk_path = os.path.join(
                remote_step_folder, disk_entry.name + ".qcow2"
            )
            log.info(f"Copying disk file to the remote location: {remote_disk_path}")
            await _copy_remote(disk_path, remote_disk_path, cfg, copy_tool)
