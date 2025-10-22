import os
import toml
import subprocess
import socket
import re
import asyncio
import logging

from simplicitee.utils.ssh import *
from simplicitee.utils.configuration_file import *
from simplicitee import *
from simplicitee.utils import get_logger
log = get_logger('simplicitee', level=logging.INFO)

async def deploy_vm(step_name, vcpu, memory, ip_address, mac_address, fde=False):
    """
    Deploy a VM image.

    Args:
        step_name (str): The step name used to identify the configuration folder in SIMPLICITEE_STEPS_FOLDER.
        vcpu (int): Number of vCPUs to allocate for the VM.
        memory (int): Amount of memory to allocate for the VM in bytes.
        ip_address (str): Static IP address to assign to the VM.
        mac_address (str): MAC address to assign to the VM.
        fde (bool): Whether the image is encrypted.
    """
    # check if the step folder and configuration file exist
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
    hypervisor = cfg.remote_config.remote_hypervisor
    hardware_type = cfg.remote_config.hardware_type

    # remote locations
    remote_step_folder_path = os.path.join(remote_home, step_name)
    remote_image_file_path = os.path.join(remote_step_folder_path, SIMPLICITEE_IMAGE_NAME)
    remote_ovmf_file_path = os.path.join(remote_step_folder_path, SIMPLICITEE_OVMF_NAME)
    remote_enc_image_file_path = os.path.join(remote_step_folder_path, SIMPLICITEE_ENC_IMAGE_NAME)
    remote_enc_kernel_path = os.path.join(remote_step_folder_path, SIMPLICITEE_DIRECT_KERNEL)
    remote_enc_initrd_path = os.path.join(remote_step_folder_path, SIMPLICITEE_DIRECT_INITRD)

    # check if all necessary files exist remotely
    log.info("Checking if all necessary files exist remotely")
    if fde:
        check_ssh_command = create_ssh_command(cfg.remote_config.ssh_config_path, cfg.remote_config.ssh_hostname, ['ls', '-l', remote_enc_image_file_path], (None, None), test=True)
    else:
        check_ssh_command = create_ssh_command(cfg.remote_config.ssh_config_path, cfg.remote_config.ssh_hostname, ['ls', '-l', remote_image_file_path], (None, None), test=True)
    process = await execute_command(check_ssh_command, stdin=False)
    stdout, stderr = await process.communicate()
    returncode = decode_ssh_returncode(check_ssh_command, process.returncode)
    out = decode_output(stdout, stderr, returncode, logger=None, success_msg="VM image exist remotely", failure_default_msg="VM image does not exist remotely")
    if out[1] == 2 : 
        log.info(f"VM image file not found remotely ({remote_image_file_path})")
        return
    
    check_ssh_command = create_ssh_command(cfg.remote_config.ssh_config_path, cfg.remote_config.ssh_hostname, ['ls', '-l', remote_ovmf_file_path], (None, None), test=True)
    process = await execute_command(check_ssh_command, stdin=False)
    stdout, stderr = await process.communicate()
    returncode = decode_ssh_returncode(check_ssh_command, process.returncode)
    out = decode_output(stdout, stderr, returncode, logger=None, success_msg="OVMF file exist remotely", failure_default_msg="OVMF file does not exist remotely")
    if out[1] == 2 : 
        log.info(f"OVMF file not found remotely ({remote_ovmf_file_path})")
        return

    # in case of FDE:
    # check for kernel and initrd if fde is True
    # get luksUUID from configuration
    # prepare qemu command extra options and kernel hashes option
    if fde:
        check_ssh_command = create_ssh_command(cfg.remote_config.ssh_config_path, cfg.remote_config.ssh_hostname, ['ls', '-l', remote_enc_kernel_path], (None, None), test=True)
        process = await execute_command(check_ssh_command, stdin=False)
        stdout, stderr = await process.communicate()
        returncode = decode_ssh_returncode(check_ssh_command, process.returncode)
        out = decode_output(stdout, stderr, returncode, logger=None, success_msg="Kernel file exist remotely", failure_default_msg="Kkernel file does not exist remotely")
        if out[1] == 2 : 
            log.info(f"Kernel file not found remotely ({remote_enc_kernel_path})")
            return
        check_ssh_command = create_ssh_command(cfg.remote_config.ssh_config_path, cfg.remote_config.ssh_hostname, ['ls', '-l', remote_enc_initrd_path], (None, None), test=True)
        process = await execute_command(check_ssh_command, stdin=False)
        stdout, stderr = await process.communicate()
        returncode = decode_ssh_returncode(check_ssh_command, process.returncode)
        out = decode_output(stdout, stderr, returncode, logger=None, success_msg="Initrd file exist remotely", failure_default_msg="Initrd file does not exist remotely")
        if out[1] == 2 : 
            log.info(f"Initrd file not found remotely ({remote_enc_initrd_path})")
            return
        luksUUID = cfg.runtime.luksUUID
        if not luksUUID:
            log.error("LUKS UUID not found in the configuration file. Cannot proceed with encrypted image deployment.")
            return
        qemu_command_extra = f"-kernel {remote_enc_kernel_path} -initrd {remote_enc_initrd_path} -append \"console=ttyS0 ip=dhcp cryptopts=source=UUID={luksUUID},target=luksroot,key={SIMPLICITEE_ROOT_LUKS_KEY_PATH},luks root=/dev/mapper/luksroot rw rootdelay=5\" "
        kernel_hashes_option = ",kernel-hashes=on"
        image_to_run = remote_enc_image_file_path
    else:
        qemu_command_extra = ""
        kernel_hashes_option = ""
        image_to_run = remote_image_file_path
    
    if hardware_type == "nocc":
        log.info("Deploying VM in no-CC mode")
        qemu_command = f"{hypervisor} -enable-kvm -machine q35 -m {memory}M -smp {vcpu} -drive if=virtio,format=qcow2,file={image_to_run} -display none -daemonize -netdev bridge,id=vmnic,br=virbr0 -device virtio-net-pci,disable-legacy=on,iommu_platform=true,netdev=vmnic,romfile=,mac={mac_address} -bios {remote_ovmf_file_path} {qemu_command_extra}"
        log.info(f"Starting VM with command: {qemu_command}")
        ssh_qemu_command = create_ssh_command(ssh_config_path, remote_host, qemu_command.split(" "), (None, None), test=False)
        process = await execute_command(ssh_qemu_command, stdin=False)
        stdout, stderr = await process.communicate()
        returncode = decode_ssh_returncode(ssh_qemu_command, process.returncode)
        out = decode_output(stdout, stderr, returncode, logger=log, success_msg="VM started successfully in no-CC mode", failure_default_msg="Failed to start VM in no-CC mode")
        if out[1]: return
        log.info("Saving runtime in the configuration file")
        cfg = mgr.update("runtime.vcpu", vcpu)
        cfg = mgr.update("runtime.memory", memory)
        cfg = mgr.update("runtime.ip_address", ip_address)
        cfg = mgr.update("runtime.mac_address", mac_address)

    elif hardware_type == "snp":
        log.info("Deploying VM in SEV-SNP mode")
        cpu_family = cfg.snp.cpu_family
        # kernel-hashes=on just to verify kernel and initrd integrity, not strictly needed
        qemu_command = f"{hypervisor} -enable-kvm -cpu {cpu_family} -machine q35 -smp {vcpu} -m {memory}M -no-reboot -bios {remote_ovmf_file_path} -netdev bridge,id=vmnic,br=virbr0 -device virtio-net-pci,disable-legacy=on,iommu_platform=true,netdev=vmnic,romfile=,mac={mac_address} -drive file={image_to_run},if=none,id=disk0,format=qcow2 -device virtio-scsi-pci,id=scsi0,disable-legacy=on,iommu_platform=true -device scsi-hd,drive=disk0,bootindex=1 -machine memory-encryption=sev0,vmport=off -object memory-backend-memfd,id=ram1,size={memory}M,share=true,prealloc=false -machine memory-backend=ram1 -object sev-snp-guest,id=sev0,policy=0x30000,cbitpos=51,reduced-phys-bits=1{kernel_hashes_option} -vga none -display none -daemonize {qemu_command_extra}"
        log.info(f"Starting VM with command: {qemu_command}")
        ssh_qemu_command = create_ssh_command(ssh_config_path, remote_host, qemu_command.split(" "), (None, None), test=False)
        process = await execute_command(ssh_qemu_command, stdin=False)
        stdout, stderr = await process.communicate()
        returncode = decode_ssh_returncode(ssh_qemu_command, process.returncode)
        out = decode_output(stdout, stderr, returncode, logger=log, success_msg="VM started successfully in SEV-SNP mode", failure_default_msg="Failed to start VM in SEV-SNP mode")
        if out[1]: return
        log.info("Saving runtime in the configuration file")
        cfg = mgr.update("runtime.vcpu", vcpu)
        cfg = mgr.update("runtime.memory", memory)
        cfg = mgr.update("runtime.ip_address", ip_address)
        cfg = mgr.update("runtime.mac_address", mac_address)

    elif hardware_type == "tdx":
        log.info("Deploying VM in TDX mode")
        # Build the command as a string to properly handle the JSON object through shell
        # The JSON object needs to be in single quotes with double quotes inside for proper shell parsing
        tdx_json = '{"qom-type":"tdx-guest","id":"tdx","quote-generation-socket":{"type":"vsock","cid":"2","port":"4050"}}'
        qemu_command = (
            f"{hypervisor} -cpu host -accel kvm "
            f"-machine q35,kernel_irqchip=split,confidential-guest-support=tdx,memory-backend=mem0 "
            f"-m {memory}M -smp {vcpu} "
            f"-object '{tdx_json}' "
            f"-object memory-backend-ram,id=mem0,size={memory}M "
            f"-bios {remote_ovmf_file_path} "
            f"-netdev bridge,id=vmnic,br=virbr0 "
            f"-device virtio-net-pci,disable-legacy=on,iommu_platform=true,netdev=vmnic,romfile=,mac={mac_address} "
            f"-drive file={image_to_run},if=none,id=disk0,format=qcow2 "
            f"-device virtio-blk-pci,drive=disk0 "
            f"-device vhost-vsock-pci,guest-cid=3 "
            f"-nographic -vga none -display none -daemonize -nodefaults "
            f"{qemu_command_extra}"
        )
        log.info(f"Starting VM with command: {qemu_command}")
        ssh_qemu_command = create_ssh_command(ssh_config_path, remote_host, [qemu_command], (None, None), test=False)
        process = await execute_command(ssh_qemu_command, stdin=False)
        stdout, stderr = await process.communicate()
        returncode = decode_ssh_returncode(ssh_qemu_command, process.returncode)
        out = decode_output(stdout, stderr, returncode, logger=log, success_msg="VM started successfully in TDX mode", failure_default_msg="Failed to start VM in TDX mode")
        if out[1]: return
        log.info("Saving runtime in the configuration file")
        cfg = mgr.update("runtime.vcpu", vcpu)
        cfg = mgr.update("runtime.memory", memory)
        cfg = mgr.update("runtime.ip_address", ip_address)
        cfg = mgr.update("runtime.mac_address", mac_address)
    else:
        log.error(f"Unsupported hardware type: {hardware_type}")
        return