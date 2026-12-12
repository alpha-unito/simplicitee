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
from simplicitee.utils.configuration_file import ConfigManager
from simplicitee.utils.ssh import (
    create_copy_remote_command,
    create_ssh_command,
    decode_output,
    decode_ssh_returncode,
    execute_command,
)

log = get_logger("simplicitee", level=logging.INFO)


async def move(
    step_name,
    copy_tool="scp",
    plain_image=False,
    enc_image=False,
    integ_image=False,
    disks=False,
):
    if not plain_image and not enc_image and not integ_image and not disks:
        log.error(
            "At least one of plain_image, enc_image, integ_image, or disks must be moved."
        )
        return

    # check if the step folder and configuration file exist
    step_folder_path = paths.get_step_folder(step_name)
    if not os.path.exists(step_folder_path):
        log.error(f"Step folder does not exist: {step_folder_path}")
        return

    # load the configuration file
    conf_file_path = paths.get_step_config_file(step_name)
    mgr = ConfigManager(conf_file_path)
    cfg = mgr.load()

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
    process = await execute_command(ssh_command, stdin=False)
    stdout, stderr = await process.communicate()
    returncode = decode_ssh_returncode(ssh_command, process.returncode)
    out = decode_output(
        stdout,
        stderr,
        returncode,
        logger=log,
        success_msg="Remote directory created successfully.",
        failure_default_msg="Unknown error during remote directory creation.",
    )
    if out[1]:
        return

    # in any case move the OVMF file
    if enc_image or plain_image or integ_image:
        # check if the OVMF file exists
        if not os.path.exists(ovmf_file_path):
            log.error(f"OVMF file does not exist: {ovmf_file_path}")
            return
        log.info(f"Copying OVMF file to the remote location: {remote_step_ovmf}")
        copy_command = create_copy_remote_command(
            cfg.remote_config.ssh_config_path,
            cfg.remote_config.ssh_hostname,
            ovmf_file_path,
            remote_step_ovmf,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
        )
        log.info(copy_command)
        process = await execute_command(copy_command, stdin=False)
        stdout, stderr = await process.communicate()
        if copy_tool == "scp":
            returncode = decode_ssh_returncode(copy_command, process.returncode)
        else:
            returncode = process.returncode
        out = decode_output(
            stdout,
            stderr,
            returncode,
            logger=log,
            success_msg=f"OVMF file copied successfully in {remote_step_ovmf}.",
            failure_default_msg="Unknown error during remote directory creation.",
        )
        if out[1]:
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
        copy_command = create_copy_remote_command(
            cfg.remote_config.ssh_config_path,
            cfg.remote_config.ssh_hostname,
            image_file_path,
            remote_step_image,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
        )
        log.info(copy_command)
        process = await execute_command(copy_command, stdin=False)
        stdout, stderr = await process.communicate()
        if copy_tool == "scp":
            returncode = decode_ssh_returncode(copy_command, process.returncode)
        else:
            returncode = process.returncode
        out = decode_output(
            stdout,
            stderr,
            returncode,
            logger=log,
            success_msg=f"Image file copied successfully in {remote_step_image}.",
            failure_default_msg="Unknown error during remote directory creation.",
        )
        if out[1]:
            return

        # copy the kernel file to the remote location
        log.info(f"Copying kernel file to the remote location: {remote_step_kernel}")
        copy_command = create_copy_remote_command(
            cfg.remote_config.ssh_config_path,
            cfg.remote_config.ssh_hostname,
            kernel_path,
            remote_step_kernel,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
        )
        log.info(copy_command)
        process = await execute_command(copy_command, stdin=False)
        stdout, stderr = await process.communicate()
        if copy_tool == "scp":
            returncode = decode_ssh_returncode(copy_command, process.returncode)
        else:
            returncode = process.returncode
        out = decode_output(
            stdout,
            stderr,
            returncode,
            logger=log,
            success_msg=f"Kernel file copied successfully in {remote_step_kernel}.",
            failure_default_msg="Unknown error during remote directory creation.",
        )
        if out[1]:
            return

        # copy the initrd file to the remote location
        log.info(f"Copying initrd file to the remote location: {remote_step_initrd}")
        copy_command = create_copy_remote_command(
            cfg.remote_config.ssh_config_path,
            cfg.remote_config.ssh_hostname,
            initrd_path,
            remote_step_initrd,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
        )
        log.info(copy_command)
        process = await execute_command(copy_command, stdin=False)
        stdout, stderr = await process.communicate()
        if copy_tool == "scp":
            returncode = decode_ssh_returncode(copy_command, process.returncode)
        else:
            returncode = process.returncode
        out = decode_output(
            stdout,
            stderr,
            returncode,
            logger=log,
            success_msg=f"Initrd file copied successfully in {remote_step_initrd}.",
            failure_default_msg="Unknown error during remote directory creation.",
        )
        if out[1]:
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
        copy_command = create_copy_remote_command(
            cfg.remote_config.ssh_config_path,
            cfg.remote_config.ssh_hostname,
            enc_image_file_path,
            remote_step_enc_image,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
        )
        log.info(copy_command)
        process = await execute_command(copy_command, stdin=False)
        stdout, stderr = await process.communicate()
        if copy_tool == "scp":
            returncode = decode_ssh_returncode(copy_command, process.returncode)
        else:
            returncode = process.returncode
        out = decode_output(
            stdout,
            stderr,
            returncode,
            logger=log,
            success_msg=f"Encrypted image file copied successfully in {remote_step_enc_image}.",
            failure_default_msg="Unknown error during remote directory creation.",
        )
        if out[1]:
            return

        # copy the encrypted kernel file to the remote location
        log.info(
            f"Copying encrypted kernel file to the remote location: {remote_step_enc_kernel}"
        )
        copy_command = create_copy_remote_command(
            cfg.remote_config.ssh_config_path,
            cfg.remote_config.ssh_hostname,
            enc_kernel_path,
            remote_step_enc_kernel,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
        )
        log.info(copy_command)
        process = await execute_command(copy_command, stdin=False)
        stdout, stderr = await process.communicate()
        if copy_tool == "scp":
            returncode = decode_ssh_returncode(copy_command, process.returncode)
        else:
            returncode = process.returncode
        out = decode_output(
            stdout,
            stderr,
            returncode,
            logger=log,
            success_msg=f"Encrypted kernel file copied successfully in {remote_step_enc_kernel}.",
            failure_default_msg="Unknown error during remote directory creation.",
        )
        if out[1]:
            return

        # copy the encrypted initrd file to the remote location
        log.info(
            f"Copying encrypted initrd file to the remote location: {remote_step_enc_initrd}"
        )
        copy_command = create_copy_remote_command(
            cfg.remote_config.ssh_config_path,
            cfg.remote_config.ssh_hostname,
            enc_initrd_path,
            remote_step_enc_initrd,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
        )
        log.info(copy_command)
        process = await execute_command(copy_command, stdin=False)
        stdout, stderr = await process.communicate()
        if copy_tool == "scp":
            returncode = decode_ssh_returncode(copy_command, process.returncode)
        else:
            returncode = process.returncode
        out = decode_output(
            stdout,
            stderr,
            returncode,
            logger=log,
            success_msg=f"Encrypted initrd file copied successfully in {remote_step_enc_initrd}.",
            failure_default_msg="Unknown error during remote directory creation.",
        )
        if out[1]:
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
        copy_command = create_copy_remote_command(
            cfg.remote_config.ssh_config_path,
            cfg.remote_config.ssh_hostname,
            integ_image_file_path,
            remote_step_integ_image,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
        )
        log.info(copy_command)
        process = await execute_command(copy_command, stdin=False)
        stdout, stderr = await process.communicate()
        if copy_tool == "scp":
            returncode = decode_ssh_returncode(copy_command, process.returncode)
        else:
            returncode = process.returncode
        out = decode_output(
            stdout,
            stderr,
            returncode,
            logger=log,
            success_msg=f"Integrity-protected image file copied successfully in {remote_step_integ_image}.",
            failure_default_msg="Unknown error during remote directory creation.",
        )
        if out[1]:
            return

        # copy the integrity-protected kernel file to the remote location
        log.info(
            f"Copying integrity-protected kernel file to the remote location: {remote_step_integ_kernel}"
        )
        copy_command = create_copy_remote_command(
            cfg.remote_config.ssh_config_path,
            cfg.remote_config.ssh_hostname,
            integ_kernel_path,
            remote_step_integ_kernel,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
        )
        log.info(copy_command)
        process = await execute_command(copy_command, stdin=False)
        stdout, stderr = await process.communicate()
        if copy_tool == "scp":
            returncode = decode_ssh_returncode(copy_command, process.returncode)
        else:
            returncode = process.returncode
        out = decode_output(
            stdout,
            stderr,
            returncode,
            logger=log,
            success_msg=f"Integrity-protected kernel file copied successfully in {remote_step_integ_kernel}.",
            failure_default_msg="Unknown error during remote directory creation.",
        )
        if out[1]:
            return

        # copy the integrity-protected initrd file to the remote location
        log.info(
            f"Copying integrity-protected initrd file to the remote location: {remote_step_integ_initrd}"
        )
        copy_command = create_copy_remote_command(
            cfg.remote_config.ssh_config_path,
            cfg.remote_config.ssh_hostname,
            integ_initrd_path,
            remote_step_integ_initrd,
            copy_tool=copy_tool,
            vm_user_ip=(None, None),
            test=False,
        )
        log.info(copy_command)
        process = await execute_command(copy_command, stdin=False)
        stdout, stderr = await process.communicate()
        if copy_tool == "scp":
            returncode = decode_ssh_returncode(copy_command, process.returncode)
        else:
            returncode = process.returncode
        out = decode_output(
            stdout,
            stderr,
            returncode,
            logger=log,
            success_msg=f"Integrity-protected initrd file copied successfully in {remote_step_integ_initrd}.",
            failure_default_msg="Unknown error during remote directory creation.",
        )
        if out[1]:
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
            copy_command = create_copy_remote_command(
                cfg.remote_config.ssh_config_path,
                cfg.remote_config.ssh_hostname,
                disk_path,
                remote_disk_path,
                copy_tool=copy_tool,
                vm_user_ip=(None, None),
                test=False,
            )
            log.info(copy_command)
            process = await execute_command(copy_command, stdin=False)
            stdout, stderr = await process.communicate()
            if copy_tool == "scp":
                returncode = decode_ssh_returncode(copy_command, process.returncode)
            else:
                returncode = process.returncode
            out = decode_output(
                stdout,
                stderr,
                returncode,
                logger=log,
                success_msg=f"Disk file {disk_entry.name}.qcow2 copied successfully in {remote_disk_path}.qcow2.",
                failure_default_msg="Unknown error during remote directory creation.",
            )
            if out[1]:
                return
