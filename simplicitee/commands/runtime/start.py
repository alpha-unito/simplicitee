import os
import toml
import subprocess
import socket
import re
import asyncio
import logging
import base64
import tempfile
import json
import shlex

from simplicitee.utils.ssh import *
from simplicitee.utils.configuration_file import *
from simplicitee.utils.policy_resource import *
from simplicitee import *
from simplicitee.utils import get_logger
log = get_logger('simplicitee', level=logging.INFO)

async def deploy_vm(step_name, vcpu, memory, ip_address, mac_address, fde=True, check_existing=True):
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
    kbs_client = cfg.attestation.kbs_client
    kbs_url = cfg.attestation.kbs_url
    kbs_cert = cfg.attestation.kbs_cert_file
    auth_private_key = cfg.attestation.kbs_admin_key

    # remote locations
    remote_step_folder_path = os.path.join(remote_home, step_name)
    remote_step_ovmf = os.path.join(remote_step_folder_path, SIMPLICITEE_OVMF_NAME)

    remote_step_image = os.path.join(remote_step_folder_path, SIMPLICITEE_IMAGE_NAME)
    remote_step_kernel = os.path.join(remote_step_folder_path, SIMPLICITEE_DIRECT_KERNEL)
    remote_step_initrd = os.path.join(remote_step_folder_path, SIMPLICITEE_DIRECT_INITRD)

    remote_step_enc_image = os.path.join(remote_step_folder_path, SIMPLICITEE_ENC_IMAGE_NAME)
    remote_step_enc_kernel = os.path.join(remote_step_folder_path, SIMPLICITEE_ENC_DIRECT_KERNEL)
    remote_step_enc_initrd = os.path.join(remote_step_folder_path, SIMPLICITEE_ENC_DIRECT_INITRD)

    # check if image file exists remotely
    if check_existing:
        log.info("Checking if all necessary files exist remotely")
        log.info("Checking for VM image file")
        if fde:
            check_ssh_command = create_ssh_command(cfg.remote_config.ssh_config_path, cfg.remote_config.ssh_hostname, ['ls', '-l', remote_step_enc_image], (None, None), test=True)
        else:
            check_ssh_command = create_ssh_command(cfg.remote_config.ssh_config_path, cfg.remote_config.ssh_hostname, ['ls', '-l', remote_step_image], (None, None), test=True)
        process = await execute_command(check_ssh_command, stdin=False)
        stdout, stderr = await process.communicate()
        returncode = decode_ssh_returncode(check_ssh_command, process.returncode)
        out = decode_output(stdout, stderr, returncode, logger=None, success_msg="VM image exist remotely", failure_default_msg="VM image does not exist remotely")
        if out[1] == 2 : 
            log.info(f"VM image file not found remotely ({remote_step_image})")
            return
    
        # check for OVMF file
        log.info("Checking for OVMF file")
        check_ssh_command = create_ssh_command(cfg.remote_config.ssh_config_path, cfg.remote_config.ssh_hostname, ['ls', '-l', remote_step_ovmf], (None, None), test=True)
        process = await execute_command(check_ssh_command, stdin=False)
        stdout, stderr = await process.communicate()
        returncode = decode_ssh_returncode(check_ssh_command, process.returncode)
        out = decode_output(stdout, stderr, returncode, logger=None, success_msg="OVMF file exist remotely", failure_default_msg="OVMF file does not exist remotely")
        if out[1] == 2 : 
            log.info(f"OVMF file not found remotely ({remote_step_ovmf})")
            return

    # check for disks
    qemu_disk_command = ""
    qemu_append_command = f" -append \"console=ttyS0 ip=dhcp step={step_name} "
    boot_index = 2
    if cfg.disks:
        for disk in cfg.disks:
            remote_disk_path = os.path.join(remote_step_folder_path, disk.name+".qcow2")
            if check_existing:
                log.info(f"Checking for additional disk files: {remote_disk_path}")
                # check that disk file exists remotely
                check_ssh_command = create_ssh_command(cfg.remote_config.ssh_config_path, cfg.remote_config.ssh_hostname, ['ls', '-l', remote_disk_path], (None, None), test=True)
                process = await execute_command(check_ssh_command, stdin=False)
                stdout, stderr = await process.communicate()
                returncode = decode_ssh_returncode(check_ssh_command, process.returncode)
                out = decode_output(stdout, stderr, returncode, logger=None, success_msg=f"Disk file {disk.name} exist remotely", failure_default_msg=f"Disk file {disk.name} does not exist remotely")
                if out[1] == 2 : 
                    log.info(f"Disk file not found remotely ({remote_disk_path})")
                    return
            qemu_disk_command += f" -drive if=none,format=qcow2,file={remote_disk_path},id={disk.name} -device scsi-hd,drive={disk.name},bootindex={boot_index} "
            # Use the stored UUID (LUKS UUID for encrypted disks, filesystem UUID for plain disks)
            disk_uuid = disk.UUID if disk.UUID else ""
            if not disk_uuid:
                log.error(f"Disk {disk.name} has no UUID set in configuration. Run prepare_data again.")
                return
            qemu_append_command += f" disk={disk.name}:{disk.mount_point}:{disk_uuid} "
            boot_index += 1
    
    # check for kernel and initrd files
    if fde:
        if check_existing:
            log.info("Checking for kernel file")
            check_ssh_command = create_ssh_command(cfg.remote_config.ssh_config_path, cfg.remote_config.ssh_hostname, ['ls', '-l', remote_step_enc_kernel], (None, None), test=True)
            process = await execute_command(check_ssh_command, stdin=False)
            stdout, stderr = await process.communicate()
            returncode = decode_ssh_returncode(check_ssh_command, process.returncode)
            out = decode_output(stdout, stderr, returncode, logger=None, success_msg="Kernel file exist remotely", failure_default_msg="Kernel file does not exist remotely")
            if out[1] == 2 : 
                log.info(f"Kernel file not found remotely ({remote_step_enc_kernel})")
                return
            log.info("Checking for initrd file")
            check_ssh_command = create_ssh_command(cfg.remote_config.ssh_config_path, cfg.remote_config.ssh_hostname, ['ls', '-l', remote_step_enc_initrd], (None, None), test=True)
            process = await execute_command(check_ssh_command, stdin=False)
            stdout, stderr = await process.communicate()
            returncode = decode_ssh_returncode(check_ssh_command, process.returncode)
            out = decode_output(stdout, stderr, returncode, logger=None, success_msg="Initrd file exist remotely", failure_default_msg="Initrd file does not exist remotely")
            if out[1] == 2 : 
                log.info(f"Initrd file not found remotely ({remote_step_enc_initrd})")
                return
        luksUUID = cfg.vm.luksUUID
        if not luksUUID:
            log.error("LUKS UUID not found in the configuration file. Cannot proceed with encrypted image deployment.")
            return
        qemu_direct_command = f" -kernel {remote_step_enc_kernel} -initrd {remote_step_enc_initrd} "
        qemu_append_command += f" cryptopts=source=UUID={luksUUID},target=luksroot,key={SIMPLICITEE_ROOT_LUKS_KEY_PATH},luks root=/dev/mapper/luksroot\" "
        kernel_hashes_option = ",kernel-hashes=on"
        image_to_run = remote_step_enc_image
        step_kernel = os.path.join(step_folder_path, SIMPLICITEE_ENC_DIRECT_KERNEL)
        step_initrd = os.path.join(step_folder_path, SIMPLICITEE_ENC_DIRECT_INITRD)
    else:
        qemu_direct_command = f" -kernel {remote_step_kernel} -initrd {remote_step_initrd} "
        kernel_hashes_option = ",kernel-hashes=on"
        qemu_append_command += f" root=/dev/sda1 rw\" "
        image_to_run = remote_step_image
        step_kernel = os.path.join(step_folder_path, SIMPLICITEE_DIRECT_KERNEL)
        step_initrd = os.path.join(step_folder_path, SIMPLICITEE_DIRECT_INITRD)
    step_ovmf = os.path.join(step_folder_path, SIMPLICITEE_OVMF_NAME)
    # Extract just the command line content without -append and quotes for measurement
    # qemu_append_command format: ' -append "console=ttyS0 ... root=/dev/mapper/luksroot" '
    cmdline_for_measurement = qemu_append_command.strip()
    if cmdline_for_measurement.startswith('-append "'):
        cmdline_for_measurement = cmdline_for_measurement[len('-append "'):]
    if cmdline_for_measurement.endswith('"'):
        cmdline_for_measurement = cmdline_for_measurement[:-1]
    cmdline_for_measurement = cmdline_for_measurement.strip()

    if hardware_type == "nocc":
        log.info("Deploying VM in no-CC mode")
        # For no-CC mode we create a minimal, unconstrained allow block so the
        # KBS can serve keys for this step. This block only matches the
        # resource-path and contains no attestation constraints.
        tok_mgr = RegoResourcePolicyFile(SIMPLICITEE_RESOURCE_POLICY_FILE)
        tok_mgr.add_allow_for_resource(f"/{step_name}/keys/", None)

        # applying the new resource policy to the KBS (same pattern as other modes)
        log.info("Applying updated resource policy to KBS")
        kbs_cmd = [
            kbs_client,
            "--cert-file", kbs_cert,
            "--url", kbs_url,
            "config",
            "--auth-private-key", auth_private_key,
            "set-resource-policy",
            "--policy-file", SIMPLICITEE_RESOURCE_POLICY_FILE
        ]
        execute_local_command(kbs_cmd, logger=log)

        qemu_command = f"{hypervisor} -enable-kvm -machine q35 -m {memory}M -smp {vcpu} -device virtio-scsi-pci,id=scsi0 -drive if=none,format=qcow2,file={image_to_run},id=root_disk -device scsi-hd,drive=root_disk,bootindex=1 {qemu_disk_command} -netdev bridge,id=vmnic,br=virbr0 -device virtio-net-pci,disable-legacy=on,iommu_platform=true,netdev=vmnic,romfile=,mac={mac_address} -display none -daemonize -bios {remote_step_ovmf} {qemu_direct_command} {qemu_append_command}"
        log.info(f"Starting VM with command: {qemu_command}")
        ssh_qemu_command = create_ssh_command(ssh_config_path, remote_host, qemu_command.split(" "), (None, None), test=False)
        process = await execute_command(ssh_qemu_command, stdin=False)
        stdout, stderr = await process.communicate()
        returncode = decode_ssh_returncode(ssh_qemu_command, process.returncode)
        out = decode_output(stdout, stderr, returncode, logger=log, success_msg="VM started successfully in no-CC mode", failure_default_msg="Failed to start VM in no-CC mode")
        if out[1]: return
    
    elif hardware_type == "snp":
        log.info("Calculating SEV-SNP measurement")
        cpu_family = cfg.snp.cpu_family
        result = calculate_sev_measurment(vcpu, cpu_family, step_ovmf, step_kernel, step_initrd, cmdline_for_measurement, hardware_type)
        log.info(f"SEV-SNP Measurement (base64): {result}")
        tok = Cpu0Token.model_validate({
            "ear.status": "affirming",
            "ear.trustworthiness-vector": {"hardware": 2, "configuration": 2},
            "ear.veraison.annotated-evidence": {
                "snp": {"measurement": f"{result}"}
            }
        })
        tok_mgr = RegoResourcePolicyFile(SIMPLICITEE_RESOURCE_POLICY_FILE)
        tok_mgr.add_allow_for_resource(f"/{step_name}/keys/", tok)

        # applying the new resource policy to the KBS
        log.info("Applying updated resource policy to KBS")
        kbs_cmd = [
            kbs_client,
            "--cert-file", kbs_cert,
            "--url", kbs_url,
            "config",
            "--auth-private-key", auth_private_key,
            "set-resource-policy",
            "--policy-file", SIMPLICITEE_RESOURCE_POLICY_FILE
        ]
        execute_local_command(kbs_cmd, logger=log)

        log.info("Deploying VM in SEV-SNP mode")
        qemu_command = f"{hypervisor} -enable-kvm -cpu {cpu_family} -machine q35 -smp {vcpu} -m {memory}M -no-reboot -bios {remote_step_ovmf} -netdev bridge,id=vmnic,br=virbr0 -device virtio-net-pci,disable-legacy=on,iommu_platform=true,netdev=vmnic,romfile=,mac={mac_address} -device virtio-scsi-pci,id=scsi0,disable-legacy=on,iommu_platform=true -drive file={image_to_run},if=none,id=root_disk,format=qcow2 -device scsi-hd,drive=root_disk,bootindex=1 {qemu_disk_command} -machine memory-encryption=sev0,vmport=off -object memory-backend-memfd,id=ram1,size={memory}M,share=true,prealloc=false -machine memory-backend=ram1 -object sev-snp-guest,id=sev0,policy=0x30000,cbitpos=51,reduced-phys-bits=1{kernel_hashes_option} -vga none -display none -daemonize {qemu_direct_command} {qemu_append_command}"
        log.info(f"Starting VM with command: {qemu_command}")

        ssh_qemu_command = create_ssh_command(ssh_config_path, remote_host, qemu_command.split(" "), (None, None), test=False)
        process = await execute_command(ssh_qemu_command, stdin=False)
        stdout, stderr = await process.communicate()
        returncode = decode_ssh_returncode(ssh_qemu_command, process.returncode)
        out = decode_output(stdout, stderr, returncode, logger=log, success_msg="VM started successfully in SEV-SNP mode", failure_default_msg="Failed to start VM in SEV-SNP mode")
        if out[1]: return

    elif hardware_type == "tdx":
        log.info("Deploying VM in TDX mode")
        # Build the command as a string to properly handle the JSON object through shell the JSON object needs to be in single quotes with double quotes inside for proper shell parsing
        tdx_json = '{"qom-type":"tdx-guest","id":"tdx","quote-generation-socket":{"type":"vsock","cid":"2","port":"4050"}}'
        log.info("Checking for free CID in the remote host")
        cid = await find_free_cid(cfg)
        if cid == 0: return
        qemu_command = (
            f"{hypervisor} -cpu host -accel kvm "
            f"-machine q35,kernel_irqchip=split,confidential-guest-support=tdx,memory-backend=mem0 "
            f"-m {memory}M -smp {vcpu} "
            f"-object '{tdx_json}' "
            f"-object memory-backend-ram,id=mem0,size={memory}M "
            f"-bios {remote_step_ovmf} "
            f"-netdev bridge,id=vmnic,br=virbr0 "
            f"-device virtio-net-pci,disable-legacy=on,iommu_platform=true,netdev=vmnic,romfile=,mac={mac_address} "
            f"-device virtio-scsi-pci,id=scsi0,disable-legacy=on,iommu_platform=true "
            f"-drive file={image_to_run},if=none,id=root_disk,format=qcow2 "
            f"-device scsi-hd,drive=root_disk,bootindex=1 "
            f"{qemu_disk_command}"
            f"-device vhost-vsock-pci,guest-cid={cid} "
            f"-nographic -vga none -display none -daemonize -nodefaults "
            f"{qemu_direct_command}"
            f"{qemu_append_command}"
        )

        log.info("Calculating TDX measurements")
        metadata_file = create_tdx_config_for_measurement(vcpu, memory, step_ovmf, step_kernel, step_initrd, cmdline_for_measurement)
        measurements = calculate_tdx_measurement(metadata_file)

        tok = Cpu0Token.model_validate({
            "ear.status": "affirming",
            "ear.trustworthiness-vector": {"hardware": 2, "configuration": 2},
            "ear.veraison.annotated-evidence": {
                "tdx" : {
                    "quote": {
                        "body": {
                            "mr_td": f"{measurements.get('MRTD')}",
                            "rtmr_1": f"{measurements.get('RTMR1')}",
                            "rtmr_2": f"{measurements.get('RTMR2')}"
                        }
                    }
                }
            }
        })
        tok_mgr = RegoResourcePolicyFile(SIMPLICITEE_RESOURCE_POLICY_FILE)
        tok_mgr.add_allow_for_resource(f"/{step_name}/keys/", tok)
        
        # applying the new resource policy to the KBS
        log.info("Applying updated resource policy to KBS")
        kbs_cmd = [
            kbs_client,
            "--cert-file", kbs_cert,
            "--url", kbs_url,
            "config",
            "--auth-private-key", auth_private_key,
            "set-resource-policy",
            "--policy-file", SIMPLICITEE_RESOURCE_POLICY_FILE
        ]
        execute_local_command(kbs_cmd, logger=log)

        log.info(f"Starting VM with command: {qemu_command}")
        ssh_qemu_command = create_ssh_command(ssh_config_path, remote_host, [qemu_command], (None, None), test=False)
        process = await execute_command(ssh_qemu_command, stdin=False)
        stdout, stderr = await process.communicate()
        returncode = decode_ssh_returncode(ssh_qemu_command, process.returncode)
        out = decode_output(stdout, stderr, returncode, logger=log, success_msg="VM started successfully in TDX mode", failure_default_msg="Failed to start VM in TDX mode")
        if out[1]: return
    else:
        log.error(f"Unsupported hardware type: {hardware_type}")
        return

    # ensure the VM has the cmdline file written 
    log.info(f"Storing the command line used to boot the VM in {SIMPLICITEE_KERNEL_CMDLINE_PATH} inside the VM (will retry until accepted)")
    heredoc_delim = 'EOF_SIMPLICITEE'
    heredoc_cmd = (
        f"cat > {SIMPLICITEE_KERNEL_CMDLINE_PATH} <<'{heredoc_delim}'\n"
        f"{cmdline_for_measurement}\n"
        f"{heredoc_delim}"
    )
    echo_shell_cmd = [
        "sh",
        "-lc",
        heredoc_cmd,
    ]
    echo_retry_timeout = 60
    echo_retry_interval = 1
    elapsed = 0
    echo_succeeded = False
    while elapsed < echo_retry_timeout:
        try:
            ssh_echo_command = create_ssh_command(ssh_config_path, remote_host, echo_shell_cmd, (cfg.vm.username, ip_address), test=True)
            process = await execute_command(ssh_echo_command, stdin=False)
            stdout, stderr = await process.communicate()
            returncode = decode_ssh_returncode(ssh_echo_command, process.returncode)
            out = decode_output(stdout, stderr, returncode, logger=None, success_msg="Command line stored successfully", failure_default_msg="Failed to store command line in the VM")
            if out[1] == 0:
                echo_succeeded = True
                log.info("Echo command executed successfully inside VM")
                break
        except Exception as e:
            log.debug(f"Attempt to write cmdline failed (elapsed {elapsed}s): {e}")

        await asyncio.sleep(echo_retry_interval)
        elapsed += echo_retry_interval
    if not echo_succeeded:
        log.error(f"Timeout ({echo_retry_timeout}s) waiting for VM to accept cmdline write")
        return

    # Poll to check VM is ready (disks mounted and unlocked)
    log.info("Waiting for VM disks to be unlocked and mounted")
    poll_timeout = 30
    poll_interval = 1
    elapsed_time = 0
    disk_unlock_complete = False
    
    while elapsed_time < poll_timeout:
        try:
            # Check if the unlock_disks.log contains FINISHED
            check_cmd = ["cat", SIMPLICITEE_UNLOCK_DISKS_LOG_PATH]
            ssh_check_command = create_ssh_command(ssh_config_path, remote_host, check_cmd, (cfg.vm.username, ip_address), test=True)
            process = await execute_command(ssh_check_command, stdin=False)
            stdout, stderr = await process.communicate()
            returncode = decode_ssh_returncode(ssh_check_command, process.returncode)
            
            if returncode == 0 and stdout:
                output = stdout.decode('utf-8', errors='ignore')
                if "FINISHED" in output:
                    log.info("Disk unlock completed successfully")
                    disk_unlock_complete = True
                    break
                if "ERROR" in output:
                    log.error("Error encountered during disk unlock inside the VM.")
                    log.error(f"Details of the log {SIMPLICITEE_UNLOCK_DISKS_LOG_PATH}:\n{output}")
                    return
            
            # Wait before next poll
            await asyncio.sleep(poll_interval)
            elapsed_time += poll_interval
            
        except Exception as e:
            log.debug(f"Polling attempt failed (elapsed: {elapsed_time}s): {e}")
            await asyncio.sleep(poll_interval)
            elapsed_time += poll_interval
    
    if not disk_unlock_complete:
        log.error(f"Timeout ({poll_timeout}s) reached while waiting for disk unlock completion. The VM is not launched properly.")
        return
    
    # Save runtime configuration
    log.info("Saving runtime in the configuration file")
    cfg = mgr.update("runtime.vcpu", vcpu)
    cfg = mgr.update("runtime.memory", memory)
    cfg = mgr.update("runtime.ip_address", ip_address)
    cfg = mgr.update("runtime.mac_address", mac_address)
    if hardware_type == "tdx":
        cfg = mgr.update("tdx.cid", cid)

def calculate_sev_measurment(vcpu, cpu_family, ovmf, kernel, initrd, cmdline, hardware_type):
    if hardware_type == "snp":
        command = [
            SIMPLICITEE_SNP_MEASUREMENT_TOOL,
            "--output-format=base64",
            f"--mode={hardware_type}",
            f"--vcpus={vcpu}",
            f"--vcpu-type={cpu_family}",
            f"--ovmf={ovmf}",
            f"--kernel={kernel}",
            f"--initrd={initrd}",
            f"--append={cmdline}"
        ]
        log.info(f"Calculating SEV-SNP measurement with command: {' '.join(command)}")
        result = execute_local_command(command, logger=log, check=True, capture_output=True)
        return result.stdout.decode().strip()
    elif hardware_type == "sev":
        return "SEV measurement"
    elif hardware_type == "es":
        return "ES measurement"

async def find_free_cid(config):
    ssh_config_path = config.remote_config.ssh_config_path
    remote_host = config.remote_config.ssh_hostname

    qemu_command = "ps -eo args | grep qemu-system | sed -n 's/.*guest-cid=\\([0-9]\\+\\).*/\\1/p'"
    ssh_qemu_command = create_ssh_command(ssh_config_path, remote_host, [qemu_command], (None, None), test=False)
    process = await execute_command(ssh_qemu_command, stdin=False)
    stdout, stderr = await process.communicate()
    returncode = decode_ssh_returncode(ssh_qemu_command, process.returncode)
    out = decode_output(stdout, stderr, returncode, logger=None, success_msg="Successfully fetched used CIDs", failure_default_msg="Failed to fetch used CIDs")
    if out[1]: return
    # in out[0] we have the used CIDs, one per line
    used_cids = set()
    for line in out[0].splitlines():
        line = line.strip()
        if line.isdigit():
            used_cids.add(int(line))
    
    # return a random free cid between 3 and 65535
    for cid in range(3, 65536):
        if cid not in used_cids:
            log.info(f"Found free CID: {cid}")
            return cid
    log.error("No free CID found")
    return 0

def create_tdx_config_for_measurement(ncpu, memory, bios, kernel, initrd, cmdline):
    # Return a JSON object containing the TDX configuration for measurement
    config = {
        "boot_config": {
            "cpus": ncpu,
            "memory": f"{memory}M",
            "bios": f"{bios}",
            "acpi_tables": SIMPLICITEE_TDX_MOK_ACPI_TABLES,
            "rsdp": SIMPLICITEE_TDX_MOK_RSDP,
            "table_loader": SIMPLICITEE_TDX_MOK_TABLE_LOADER,
            "boot_order": SIMPLICITEE_TDX_MOK_BOOTORDER,
            "path_boot_xxxx": SIMPLICITEE_TDX_MOK_FOLDER
        },
        "direct": {
            "kernel": f"{kernel}",
            "initrd": f"{initrd}",
            "cmdline": f"{cmdline}"
        }
    }
    # print to temporary file and return the file path
    # Open temporary file in text mode so json.dump can write str (not bytes).
    with tempfile.NamedTemporaryFile(delete=False, mode='w', encoding='utf-8') as tmp_file:
        json.dump(config, tmp_file)
        return tmp_file.name

def calculate_tdx_measurement(metadata_file):
    command = [
        SIMPLICITEE_TDX_MEASUREMENT_TOOL,
        "--two-pass-add-pages",
        metadata_file
    ]
    log.info(f"Running TDX measurement with command: {' '.join(command)}")
    result = execute_local_command(command, logger=log, check=True, capture_output=True)
    measurements = {}
    for line in result.stdout.decode().strip().splitlines():
        if line.startswith("MRTD:"):
            measurements["MRTD"] = line.split(":", 1)[1].strip()
        elif line.startswith("RTMR0:"):
            measurements["RTMR0"] = line.split(":", 1)[1].strip()
        elif line.startswith("RTMR1:"):
            measurements["RTMR1"] = line.split(":", 1)[1].strip()
        elif line.startswith("RTMR2:"):
            measurements["RTMR2"] = line.split(":", 1)[1].strip()
    return measurements