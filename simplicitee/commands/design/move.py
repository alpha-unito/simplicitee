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
from simplicitee.utils.ssh import (
    create_ssh_command,
    run_remote_copy,
    run_ssh,
)

log = get_logger("simplicitee", level=logging.INFO)


async def move(
    step_name: str,
    copy_tool: str = "scp",
    plain_image: bool = False,
    enc_image: bool = False,
    integ_image: bool = False,
    disks: bool = False,
) -> None:
    if not plain_image and not enc_image and not integ_image and not disks:
        log.error(
            "At least one of plain_image, enc_image, integ_image, or disks must be moved."
        )
        return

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
        success_msg="Remote directory created successfully.",
        failure_default_msg="Unknown error during remote directory creation.",
    )
    if returncode:
        return

    # in any case move the OVMF file
    if enc_image or plain_image or integ_image:
        # check if the OVMF file exists
        if not os.path.exists(ovmf_file_path):
            log.error(f"OVMF file does not exist: {ovmf_file_path}")
            return
        log.info(f"Copying OVMF file to the remote location: {remote_step_ovmf}")
        _, returncode = await run_remote_copy(
            ovmf_file_path,
            remote_step_ovmf,
            ssh_config_path=cfg.remote_config.ssh_config_path,
            ssh_hostname=cfg.remote_config.ssh_hostname,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
            logger=log,
            success_msg=f"OVMF file copied successfully in {remote_step_ovmf}.",
            failure_default_msg="Unknown error during remote file copy.",
        )
        if returncode:
            return

    # if plain_image is True, move the plain image
    if plain_image:
        # check if files exist
        if not os.path.exists(image_file_path):
            log.error(f"Image file does not exist: {image_file_path}")
            return
        if not os.path.exists(kernel_path):
            log.error(f"Kernel file for direct boot does not exist: {kernel_path}")
            return
        if not os.path.exists(initrd_path):
            log.error(f"initrd file  for direct boot does not exist: {initrd_path}")
            return

        # copy the image file to the remote location
        log.info(f"Copying image file to the remote location: {remote_step_image}")
        _, returncode = await run_remote_copy(
            image_file_path,
            remote_step_image,
            ssh_config_path=cfg.remote_config.ssh_config_path,
            ssh_hostname=cfg.remote_config.ssh_hostname,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
            logger=log,
            success_msg=f"Image file copied successfully in {remote_step_image}.",
            failure_default_msg="Unknown error during remote file copy.",
        )
        if returncode:
            return

        # copy the kernel file to the remote location
        log.info(f"Copying kernel file to the remote location: {remote_step_kernel}")
        _, returncode = await run_remote_copy(
            kernel_path,
            remote_step_kernel,
            ssh_config_path=cfg.remote_config.ssh_config_path,
            ssh_hostname=cfg.remote_config.ssh_hostname,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
            logger=log,
            success_msg=f"Kernel file copied successfully in {remote_step_kernel}.",
            failure_default_msg="Unknown error during remote file copy.",
        )
        if returncode:
            return

        # copy the initrd file to the remote location
        log.info(f"Copying initrd file to the remote location: {remote_step_initrd}")
        _, returncode = await run_remote_copy(
            initrd_path,
            remote_step_initrd,
            ssh_config_path=cfg.remote_config.ssh_config_path,
            ssh_hostname=cfg.remote_config.ssh_hostname,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
            logger=log,
            success_msg=f"Initrd file copied successfully in {remote_step_initrd}.",
            failure_default_msg="Unknown error during remote file copy.",
        )
        if returncode:
            return

    # if enc_image is True, move the encrypted image, kernel and initrd
    if enc_image:
        # check if the encrypted image file exists
        if not os.path.exists(enc_image_file_path):
            log.error(f"Encrypted image file does not exist: {enc_image_file_path}")
            return
        if not os.path.exists(enc_kernel_path):
            log.error(f"Kernel file for direct boot does not exist: {enc_kernel_path}")
            return
        if not os.path.exists(enc_initrd_path):
            log.error(f"initrd file  for direct boot does not exist: {enc_initrd_path}")
            return
        if not cfg.vm.luksUUID:
            log.error(
                "LUKS UUID for root disk is not set in the configuration. Cannot move encrypted image."
            )
            return

        # copy the encrypted image file to the remote location
        log.info(
            f"Copying encrypted image file to the remote location: {remote_step_enc_image}"
        )
        _, returncode = await run_remote_copy(
            enc_image_file_path,
            remote_step_enc_image,
            ssh_config_path=cfg.remote_config.ssh_config_path,
            ssh_hostname=cfg.remote_config.ssh_hostname,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
            logger=log,
            success_msg=f"Encrypted image file copied successfully in {remote_step_enc_image}.",
            failure_default_msg="Unknown error during remote file copy.",
        )
        if returncode:
            return

        # copy the encrypted kernel file to the remote location
        log.info(
            f"Copying encrypted kernel file to the remote location: {remote_step_enc_kernel}"
        )
        _, returncode = await run_remote_copy(
            enc_kernel_path,
            remote_step_enc_kernel,
            ssh_config_path=cfg.remote_config.ssh_config_path,
            ssh_hostname=cfg.remote_config.ssh_hostname,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
            logger=log,
            success_msg=f"Encrypted kernel file copied successfully in {remote_step_enc_kernel}.",
            failure_default_msg="Unknown error during remote file copy.",
        )
        if returncode:
            return

        # copy the encrypted initrd file to the remote location
        log.info(
            f"Copying encrypted initrd file to the remote location: {remote_step_enc_initrd}"
        )
        _, returncode = await run_remote_copy(
            enc_initrd_path,
            remote_step_enc_initrd,
            ssh_config_path=cfg.remote_config.ssh_config_path,
            ssh_hostname=cfg.remote_config.ssh_hostname,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
            logger=log,
            success_msg=f"Encrypted initrd file copied successfully in {remote_step_enc_initrd}.",
            failure_default_msg="Unknown error during remote file copy.",
        )
        if returncode:
            return

    if integ_image:
        # check if the integrity-protected image file exists
        if not os.path.exists(integ_image_file_path):
            log.error(
                f"Integrity-protected image file does not exist: {integ_image_file_path}"
            )
            return
        if not os.path.exists(integ_kernel_path):
            log.error(
                f"Kernel file for direct boot does not exist: {integ_kernel_path}"
            )
            return
        if not os.path.exists(integ_initrd_path):
            log.error(
                f"initrd file  for direct boot does not exist: {integ_initrd_path}"
            )
            return
        if not cfg.vm.luksUUID_integrity:
            log.error(
                "LUKS UUID for integrity-protected root disk is not set in the configuration. Cannot move integrity-protected image."
            )
            return

        # copy the integrity-protected image file to the remote location
        log.info(
            f"Copying integrity-protected image file to the remote location: {remote_step_integ_image}"
        )
        _, returncode = await run_remote_copy(
            integ_image_file_path,
            remote_step_integ_image,
            ssh_config_path=cfg.remote_config.ssh_config_path,
            ssh_hostname=cfg.remote_config.ssh_hostname,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
            logger=log,
            success_msg=f"Integrity-protected image file copied successfully in {remote_step_integ_image}.",
            failure_default_msg="Unknown error during remote file copy.",
        )
        if returncode:
            return

        # copy the integrity-protected kernel file to the remote location
        log.info(
            f"Copying integrity-protected kernel file to the remote location: {remote_step_integ_kernel}"
        )
        _, returncode = await run_remote_copy(
            integ_kernel_path,
            remote_step_integ_kernel,
            ssh_config_path=cfg.remote_config.ssh_config_path,
            ssh_hostname=cfg.remote_config.ssh_hostname,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
            logger=log,
            success_msg=f"Integrity-protected kernel file copied successfully in {remote_step_integ_kernel}.",
            failure_default_msg="Unknown error during remote file copy.",
        )
        if returncode:
            return

        # copy the integrity-protected initrd file to the remote location
        log.info(
            f"Copying integrity-protected initrd file to the remote location: {remote_step_integ_initrd}"
        )
        _, returncode = await run_remote_copy(
            integ_initrd_path,
            remote_step_integ_initrd,
            ssh_config_path=cfg.remote_config.ssh_config_path,
            ssh_hostname=cfg.remote_config.ssh_hostname,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
            logger=log,
            success_msg=f"Integrity-protected initrd file copied successfully in {remote_step_integ_initrd}.",
            failure_default_msg="Unknown error during remote file copy.",
        )
        if returncode:
            return

    # move the disks if any
    if cfg.disks and disks:
        for disk_entry in cfg.disks:
            disk_path = os.path.join(step_folder_path, disk_entry.name + ".qcow2")
            remote_disk_path = os.path.join(
                remote_step_folder, disk_entry.name + ".qcow2"
            )
            if not os.path.exists(disk_path):
                log.error(f"Disk file does not exist: {disk_path}")
                return
            log.info(f"Copying disk file to the remote location: {remote_disk_path}")
            _, returncode = await run_remote_copy(
                disk_path,
                remote_disk_path,
                ssh_config_path=cfg.remote_config.ssh_config_path,
                ssh_hostname=cfg.remote_config.ssh_hostname,
                copy_tool=copy_tool,
                vm_user_ip=(None, None),
                test=False,
                logger=log,
                success_msg=f"Disk file {disk_entry.name}.qcow2 copied successfully in {remote_disk_path}.qcow2.",
                failure_default_msg="Unknown error during remote file copy.",
            )
            if returncode:
                return
