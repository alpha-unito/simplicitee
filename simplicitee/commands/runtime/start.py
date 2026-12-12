import asyncio
import json
import logging
import os
import tempfile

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
from simplicitee.commands.runtime.exec import execute_on_vm
from simplicitee.utils import get_logger, paths
from simplicitee.utils.configuration_file import ConfigManager
from simplicitee.utils.policy_resource import Cpu0Token, RegoResourcePolicyFile
from simplicitee.utils.ssh import (
    create_ssh_command,
    decode_output,
    decode_ssh_returncode,
    execute_command,
    execute_local_command,
)

log = get_logger("simplicitee", level=logging.INFO)


async def deploy_vm(step_name, vcpu, memory, ip_address, mac_address, fde, **extra):
    """
    Deploy a VM image.

    Args:
        step_name (str): The step name used to identify the configuration folder under the steps folder.
        vcpu (int): Number of vCPUs to allocate for the VM.
        memory (int): Amount of memory to allocate for the VM in bytes.
        ip_address (str): Static IP address to assign to the VM.
        mac_address (str): MAC address to assign to the VM.
        fde (str): "plain" or "enc" or "integ" to indicate whether the image is plain, encrypted, or integrity-protected.
    """
    # if some extra kwargs are provided, log them
    nocc = ""
    if extra:
        log.info("Extra deployment parameter:")
        for key, value in extra.items():
            log.info(f"  {key}: {value}")
        nocc = extra["extra"].get("nocc", "")

    # check that step folder exists
    step_folder_path = paths.get_step_folder(step_name)
    if not os.path.exists(step_folder_path):
        log.error(f"Step folder does not exist: {step_folder_path}")
        return

    # load the configuration file
    conf_file_path = paths.get_step_config_file(step_name)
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

    step_ovmf = os.path.join(step_folder_path, STEE_OVMF_NAME)
    remote_step_ovmf = os.path.join(remote_step_folder_path, STEE_OVMF_NAME)
    if fde == "enc":
        remote_step_image = os.path.join(remote_step_folder_path, STEE_ENC_IMAGE_NAME)
        remote_step_kernel = os.path.join(
            remote_step_folder_path, STEE_ENC_DIRECT_KERNEL
        )
        remote_step_initrd = os.path.join(
            remote_step_folder_path, STEE_ENC_DIRECT_INITRD
        )
        step_kernel = os.path.join(step_folder_path, STEE_ENC_DIRECT_KERNEL)
        step_initrd = os.path.join(step_folder_path, STEE_ENC_DIRECT_INITRD)
        luksUUID = cfg.vm.luksUUID
        luks_key_path = paths.get_luks_key_path(False)
    elif fde == "integ":
        remote_step_image = os.path.join(remote_step_folder_path, STEE_INTEG_IMAGE_NAME)
        remote_step_kernel = os.path.join(
            remote_step_folder_path, STEE_INTEG_DIRECT_KERNEL
        )
        remote_step_initrd = os.path.join(
            remote_step_folder_path, STEE_INTEG_DIRECT_INITRD
        )
        step_kernel = os.path.join(step_folder_path, STEE_INTEG_DIRECT_KERNEL)
        step_initrd = os.path.join(step_folder_path, STEE_INTEG_DIRECT_INITRD)
        luksUUID = cfg.vm.luksUUID_integrity
        luks_key_path = paths.get_luks_key_path(True)
    else:
        remote_step_image = os.path.join(remote_step_folder_path, STEE_IMAGE_NAME)
        remote_step_kernel = os.path.join(remote_step_folder_path, STEE_DIRECT_KERNEL)
        remote_step_initrd = os.path.join(remote_step_folder_path, STEE_DIRECT_INITRD)
        step_kernel = os.path.join(step_folder_path, STEE_DIRECT_KERNEL)
        step_initrd = os.path.join(step_folder_path, STEE_DIRECT_INITRD)

    if fde in ["enc", "integ"] and not luksUUID:
        log.error(
            "LUKS UUID not found in the configuration file. Cannot proceed with encrypted image deployment."
        )
        return

    # check if image file exists remotely
    log.info("Checking remotely for VM image file")
    check_ssh_command = create_ssh_command(
        cfg.remote_config.ssh_config_path,
        cfg.remote_config.ssh_hostname,
        ["ls", "-l", remote_step_image],
        (None, None),
        test=True,
    )
    process = await execute_command(check_ssh_command, stdin=False)
    stdout, stderr = await process.communicate()
    returncode = decode_ssh_returncode(check_ssh_command, process.returncode)
    out = decode_output(
        stdout,
        stderr,
        returncode,
        logger=None,
        success_msg="VM image exist remotely",
        failure_default_msg="VM image does not exist remotely",
    )
    if out[1] == 2:
        log.info(f"VM image file not found remotely ({remote_step_image})")
        return

    # check for OVMF file
    log.info("Checking remotely for OVMF file")
    check_ssh_command = create_ssh_command(
        cfg.remote_config.ssh_config_path,
        cfg.remote_config.ssh_hostname,
        ["ls", "-l", remote_step_ovmf],
        (None, None),
        test=True,
    )
    process = await execute_command(check_ssh_command, stdin=False)
    stdout, stderr = await process.communicate()
    returncode = decode_ssh_returncode(check_ssh_command, process.returncode)
    out = decode_output(
        stdout,
        stderr,
        returncode,
        logger=None,
        success_msg="OVMF file exist remotely",
        failure_default_msg="OVMF file does not exist remotely",
    )
    if out[1] == 2:
        log.info(f"OVMF file not found remotely ({remote_step_ovmf})")
        return

    # check for disks
    qemu_disk_command = ""
    qemu_append_command = f' -append "console=ttyS0 ip=dhcp step={step_name} '
    boot_index = 2
    if cfg.disks:
        for disk in cfg.disks:
            remote_disk_path = os.path.join(
                remote_step_folder_path, disk.name + ".qcow2"
            )
            log.info(f"Checking remotely for additional disk files: {remote_disk_path}")
            # check that disk file exists remotely
            check_ssh_command = create_ssh_command(
                cfg.remote_config.ssh_config_path,
                cfg.remote_config.ssh_hostname,
                ["ls", "-l", remote_disk_path],
                (None, None),
                test=True,
            )
            process = await execute_command(check_ssh_command, stdin=False)
            stdout, stderr = await process.communicate()
            returncode = decode_ssh_returncode(check_ssh_command, process.returncode)
            out = decode_output(
                stdout,
                stderr,
                returncode,
                logger=None,
                success_msg=f"Disk file {disk.name} exist remotely",
                failure_default_msg=f"Disk file {disk.name} does not exist remotely",
            )
            if out[1] == 2:
                log.info(f"Disk file not found remotely ({remote_disk_path})")
                return
            qemu_disk_command += f" -drive if=none,format=qcow2,file={remote_disk_path},id={disk.name} -device scsi-hd,drive={disk.name},bootindex={boot_index} "
            # Use the stored UUID (LUKS UUID for encrypted disks, filesystem UUID for plain disks)
            disk_uuid = disk.UUID if disk.UUID else ""
            if not disk_uuid:
                log.error(
                    f"Disk {disk.name} has no UUID set in configuration. Run prepare_data again."
                )
                return
            qemu_append_command += f" disk={disk.name}:{disk.mount_point}:{disk_uuid} "
            boot_index += 1

    # check for kernel and initrd files
    log.info("Checking remotely for kernel file")
    check_ssh_command = create_ssh_command(
        cfg.remote_config.ssh_config_path,
        cfg.remote_config.ssh_hostname,
        ["ls", "-l", remote_step_kernel],
        (None, None),
        test=True,
    )
    process = await execute_command(check_ssh_command, stdin=False)
    stdout, stderr = await process.communicate()
    returncode = decode_ssh_returncode(check_ssh_command, process.returncode)
    out = decode_output(
        stdout,
        stderr,
        returncode,
        logger=None,
        success_msg="Kernel file exist remotely",
        failure_default_msg="Kernel file does not exist remotely",
    )
    if out[1] == 2:
        log.info(f"Kernel file not found remotely ({remote_step_kernel})")
        return

    log.info("Checking remotely for initrd file")
    check_ssh_command = create_ssh_command(
        cfg.remote_config.ssh_config_path,
        cfg.remote_config.ssh_hostname,
        ["ls", "-l", remote_step_initrd],
        (None, None),
        test=True,
    )
    process = await execute_command(check_ssh_command, stdin=False)
    stdout, stderr = await process.communicate()
    returncode = decode_ssh_returncode(check_ssh_command, process.returncode)
    out = decode_output(
        stdout,
        stderr,
        returncode,
        logger=None,
        success_msg="Initrd file exist remotely",
        failure_default_msg="Initrd file does not exist remotely",
    )
    if out[1] == 2:
        log.info(f"Initrd file not found remotely ({remote_step_initrd})")
        return

    if fde in ["enc", "integ"]:
        qemu_append_command += f' cryptopts=source=UUID={luksUUID},target=luksroot,key={luks_key_path},luks root=/dev/mapper/luksroot" '
    else:
        qemu_append_command += ' root=/dev/sda1 rw" '

    kernel_hashes_option = ",kernel-hashes=on"
    qemu_direct_command = f" -kernel {remote_step_kernel} -initrd {remote_step_initrd} "

    # extract just the command line content without -append and quotes for measurement
    cmdline_for_measurement = qemu_append_command.strip()
    cmdline_for_measurement = cmdline_for_measurement.removeprefix('-append "')
    cmdline_for_measurement = cmdline_for_measurement.removesuffix('"')
    cmdline_for_measurement = cmdline_for_measurement.strip()

    resource_policy_file = os.path.join(
        paths.get_home(), "attestation", "resource_policy.rego"
    )
    if hardware_type == "nocc":
        log.info("Deploying VM in no-CC mode")
        tok_mgr = RegoResourcePolicyFile(resource_policy_file)
        tok_mgr.add_allow_for_resource(f"/{step_name}/keys/", None)

        # applying the new resource policy to the KBS (same pattern as other modes)
        log.info("Applying updated resource policy to KBS")
        kbs_cmd = [
            kbs_client,
            "--cert-file",
            kbs_cert,
            "--url",
            kbs_url,
            "config",
            "--auth-private-key",
            auth_private_key,
            "set-resource-policy",
            "--policy-file",
            resource_policy_file,
        ]
        execute_local_command(kbs_cmd, logger=log)

        qemu_command = f"{hypervisor} -enable-kvm -machine q35 -m {memory}M -smp {vcpu} -device virtio-scsi-pci,id=scsi0 -drive if=none,format=qcow2,file={remote_step_image},id=root_disk -device scsi-hd,drive=root_disk,bootindex=1 {qemu_disk_command} -netdev bridge,id=vmnic,br=virbr0 -device virtio-net-pci,disable-legacy=on,iommu_platform=true,netdev=vmnic,romfile=,mac={mac_address} -display none -daemonize -bios {remote_step_ovmf} {qemu_direct_command} {qemu_append_command}"
        log.info(f"Starting VM with command: {qemu_command}")

        ssh_qemu_command = create_ssh_command(
            ssh_config_path,
            remote_host,
            qemu_command.split(" "),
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
            success_msg="VM started successfully in no-CC mode",
            failure_default_msg="Failed to start VM in no-CC mode",
        )
        if out[1]:
            return

    elif hardware_type == "snp":
        cpu_family = cfg.snp.cpu_family
        if nocc == "":
            log.info("Calculating SEV-SNP measurement")
            result = calculate_sev_measurment(
                vcpu,
                cpu_family,
                step_ovmf,
                step_kernel,
                step_initrd,
                cmdline_for_measurement,
                hardware_type,
            )
            log.info(f"SEV-SNP Measurement (base64): {result}")
            tok = Cpu0Token.model_validate(
                {
                    "ear.status": "affirming",
                    "ear.trustworthiness-vector": {"hardware": 2, "configuration": 2},
                    "ear.veraison.annotated-evidence": {
                        "snp": {"measurement": f"{result}"}
                    },
                }
            )
            tok_mgr = RegoResourcePolicyFile(resource_policy_file)
            tok_mgr.add_allow_for_resource(f"/{step_name}/keys/", tok)
            log.info("Deploying VM in SEV-SNP mode")
            qemu_command = f"{hypervisor} -enable-kvm -cpu {cpu_family} -machine q35 -smp {vcpu} -m {memory}M -no-reboot -bios {remote_step_ovmf} -netdev bridge,id=vmnic,br=virbr0 -device virtio-net-pci,disable-legacy=on,iommu_platform=true,netdev=vmnic,romfile=,mac={mac_address} -device virtio-scsi-pci,id=scsi0,disable-legacy=on,iommu_platform=true -drive file={remote_step_image},if=none,id=root_disk,format=qcow2 -device scsi-hd,drive=root_disk,bootindex=1 {qemu_disk_command} -machine memory-encryption=sev0,vmport=off -object memory-backend-memfd,id=ram1,size={memory}M,share=true,prealloc=false -machine memory-backend=ram1 -object sev-snp-guest,id=sev0,policy=0x30000,cbitpos=51,reduced-phys-bits=1{kernel_hashes_option} -vga none -display none -daemonize {qemu_direct_command} {qemu_append_command}"
            log.info(f"Starting VM with command: {qemu_command}")
        else:
            tok_mgr = RegoResourcePolicyFile(resource_policy_file)
            tok_mgr.add_allow_for_resource(f"/{step_name}/keys/", None)
            log.info("Deploying VM in without SEV-SNP mode")
            qemu_command = f"{hypervisor} -enable-kvm -cpu {cpu_family} -machine q35,vmport=off -smp {vcpu} -m {memory}M -no-reboot -netdev bridge,id=vmnic,br=virbr0 -device virtio-net-pci,disable-legacy=on,iommu_platform=true,netdev=vmnic,romfile=,mac={mac_address} -device virtio-scsi-pci,id=scsi0,disable-legacy=on,iommu_platform=true -drive file={remote_step_image},if=none,id=root_disk,format=qcow2 -device scsi-hd,drive=root_disk,bootindex=1 {qemu_disk_command} -vga none -display none -daemonize {qemu_direct_command} {qemu_append_command}"
            log.info(f"Starting VM with command: {qemu_command}")

        # applying the new resource policy to the KBS
        log.info("Applying updated resource policy to KBS")
        kbs_cmd = [
            kbs_client,
            "--cert-file",
            kbs_cert,
            "--url",
            kbs_url,
            "config",
            "--auth-private-key",
            auth_private_key,
            "set-resource-policy",
            "--policy-file",
            resource_policy_file,
        ]
        execute_local_command(kbs_cmd, logger=log)

        ssh_qemu_command = create_ssh_command(
            ssh_config_path,
            remote_host,
            qemu_command.split(" "),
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
            success_msg=f"VM {step_name} started successfully",
            failure_default_msg=f"Failed to start VM {step_name}",
        )
        if out[1]:
            return

    elif hardware_type == "tdx":
        log.info("Deploying VM in TDX mode")
        # Build the command as a string to properly handle the JSON object through shell the JSON object needs to be in single quotes with double quotes inside for proper shell parsing
        tdx_json = '{"qom-type":"tdx-guest","id":"tdx","quote-generation-socket":{"type":"vsock","cid":"2","port":"4050"}}'
        if nocc == "":
            log.info("Checking for free CID in the remote host")
            cid = await find_free_cid(cfg)
            if cid == 0:
                return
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
                f"-drive file={remote_step_image},if=none,id=root_disk,format=qcow2 "
                f"-device scsi-hd,drive=root_disk,bootindex=1 "
                f"{qemu_disk_command}"
                f"-device vhost-vsock-pci,guest-cid={cid} "
                f"-nographic -vga none -display none -daemonize -nodefaults "
                f"{qemu_direct_command}"
                f"{qemu_append_command}"
            )

            log.info("Calculating TDX measurements")
            metadata_file = create_tdx_config_for_measurement(
                vcpu,
                memory,
                step_ovmf,
                step_kernel,
                step_initrd,
                cmdline_for_measurement,
            )
            measurements = calculate_tdx_measurement(metadata_file)

            tok = Cpu0Token.model_validate(
                {
                    "ear.status": "affirming",
                    "ear.trustworthiness-vector": {"hardware": 2, "configuration": 2},
                    "ear.veraison.annotated-evidence": {
                        "tdx": {
                            "quote": {
                                "body": {
                                    "mr_td": f"{measurements.get('MRTD')}",
                                    "rtmr_1": f"{measurements.get('RTMR1')}",
                                    "rtmr_2": f"{measurements.get('RTMR2')}",
                                }
                            }
                        }
                    },
                }
            )
            tok_mgr = RegoResourcePolicyFile(resource_policy_file)
            tok_mgr.add_allow_for_resource(f"/{step_name}/keys/", tok)
        else:
            qemu_command = (
                f"{hypervisor} -cpu host -accel kvm "
                f"-machine q35,kernel_irqchip=split "
                f"-m {memory}M -smp {vcpu} "
                f"-bios {remote_step_ovmf} "
                f"-netdev bridge,id=vmnic,br=virbr0 "
                f"-device virtio-net-pci,disable-legacy=on,iommu_platform=true,netdev=vmnic,romfile=,mac={mac_address} "
                f"-device virtio-scsi-pci,id=scsi0,disable-legacy=on,iommu_platform=true "
                f"-drive file={remote_step_image},if=none,id=root_disk,format=qcow2 "
                f"-device scsi-hd,drive=root_disk,bootindex=1 "
                f"{qemu_disk_command}"
                f"-nographic -vga none -display none -daemonize -nodefaults "
                f"{qemu_direct_command}"
                f"{qemu_append_command}"
            )

            tok_mgr = RegoResourcePolicyFile(resource_policy_file)
            tok_mgr.add_allow_for_resource(f"/{step_name}/keys/", None)

        # applying the new resource policy to the KBS
        log.info("Applying updated resource policy to KBS")
        kbs_cmd = [
            kbs_client,
            "--cert-file",
            kbs_cert,
            "--url",
            kbs_url,
            "config",
            "--auth-private-key",
            auth_private_key,
            "set-resource-policy",
            "--policy-file",
            resource_policy_file,
        ]
        execute_local_command(kbs_cmd, logger=log)

        log.info(f"Starting VM with command: {qemu_command}")
        ssh_qemu_command = create_ssh_command(
            ssh_config_path, remote_host, [qemu_command], (None, None), test=False
        )
        process = await execute_command(ssh_qemu_command, stdin=False)
        stdout, stderr = await process.communicate()
        returncode = decode_ssh_returncode(ssh_qemu_command, process.returncode)
        out = decode_output(
            stdout,
            stderr,
            returncode,
            logger=log,
            success_msg="VM started successfully in TDX mode",
            failure_default_msg="Failed to start VM in TDX mode",
        )
        if out[1]:
            return
    else:
        log.error(f"Unsupported hardware type: {hardware_type}")
        return

    # ensure the VM has the cmdline file written
    kernel_cmdline_path = os.path.join(tempfile.gettempdir(), "cmdline.txt")
    log.info(
        f"Storing the command line used to boot the VM in {kernel_cmdline_path} "
        "inside the VM (will retry until accepted)"
    )
    heredoc_delim = "EOF_SIMPLICITEE"
    heredoc_cmd = (
        f"cat > {kernel_cmdline_path} <<'{heredoc_delim}'\n"
        f"{cmdline_for_measurement}\n"
        f"{heredoc_delim}"
    )
    echo_shell_cmd = [
        "sh",
        "-lc",
        heredoc_cmd,
    ]
    out = await execute_on_vm(
        step_name,
        echo_shell_cmd,
        test=True,
        quiet=False,
        stdin=False,
        vm_user_ip=(cfg.vm.username, ip_address),
    )
    if out[1] == 0:
        log.info(f"Echo command executed successfully inside VM {step_name}")
    else:
        log.error(f"Failed to write cmdline inside VM {step_name}: {out[0]}")
        return

    # poll to check VM is ready (disks mounted and unlocked)
    log.info(f"Waiting for VM {step_name} disks to be unlocked and mounted")
    numbers_of_reads = 30
    disk_unlock_complete = False
    check_cmd = ["cat", "/run/unlock_disks.log"]
    for _ in range(numbers_of_reads):
        out = await execute_on_vm(
            step_name,
            check_cmd,
            test=True,
            quiet=False,
            stdin=False,
            vm_user_ip=(cfg.vm.username, ip_address),
        )
        if out[1] == 0:
            output = out[0]
            if "FINISHED" in output:
                disk_unlock_complete = True
                log.info(
                    f"VM {step_name} disks unlocked and mounted (FINISHED detected)"
                )
                break
            elif "ERROR" in output:
                log.error(
                    f"Error found in unlock_disks log inside VM {step_name}\n: {output}"
                )
                return
            else:
                log.info(
                    f"Disk unlock not yet complete inside VM {step_name}, retrying in 1 seconds"
                )
                await asyncio.sleep(1)
    if not disk_unlock_complete:
        log.error(
            f"After {numbers_of_reads} reads the VM did not unlock disks. Output of the log of the disks:\n{output}"
        )
        return

    # Save runtime configuration
    log.info("Saving runtime in the configuration file")
    runtime_updates = {
        "runtime.vcpu": vcpu,
        "runtime.memory": memory,
        "runtime.ip_address": ip_address,
        "runtime.mac_address": mac_address,
        "runtime.fde": fde,
    }
    if hardware_type == "tdx" and nocc == "":
        runtime_updates["tdx.cid"] = cid
    mgr.update_many(runtime_updates)


def calculate_sev_measurment(
    vcpu, cpu_family, ovmf, kernel, initrd, cmdline, hardware_type
):
    match hardware_type:
        case "snp":
            command = [
                os.path.join(
                    paths.get_images_folder("snp"),
                    "sev-snp-measure",
                    "sev-snp-measure.py",
                ),
                "--output-format=base64",
                f"--mode={hardware_type}",
                f"--vcpus={vcpu}",
                f"--vcpu-type={cpu_family}",
                f"--ovmf={ovmf}",
                f"--kernel={kernel}",
                f"--initrd={initrd}",
                f"--append={cmdline}",
            ]
            log.info(
                f"Calculating SEV-SNP measurement with command: {' '.join(command)}"
            )
            result = execute_local_command(
                command, logger=log, check=True, capture_output=True
            )
            return result.stdout.decode().strip()
        case "sev":
            return "SEV measurement"
        case "es":
            return "ES measurement"


async def find_free_cid(config):
    ssh_config_path = config.remote_config.ssh_config_path
    remote_host = config.remote_config.ssh_hostname

    qemu_command = (
        "ps -eo args | grep qemu-system | sed -n 's/.*guest-cid=\\([0-9]\\+\\).*/\\1/p'"
    )
    ssh_qemu_command = create_ssh_command(
        ssh_config_path, remote_host, [qemu_command], (None, None), test=False
    )
    process = await execute_command(ssh_qemu_command, stdin=False)
    stdout, stderr = await process.communicate()
    returncode = decode_ssh_returncode(ssh_qemu_command, process.returncode)
    out = decode_output(
        stdout,
        stderr,
        returncode,
        logger=None,
        success_msg="Successfully fetched used CIDs",
        failure_default_msg="Failed to fetch used CIDs",
    )
    if out[1]:
        return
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
    MOK_FOLDER = os.path.join(paths.get_images_folder("tdx"), "tdx-measure", "mok")
    config = {
        "boot_config": {
            "cpus": ncpu,
            "memory": f"{memory}M",
            "bios": f"{bios}",
            "acpi_tables": os.path.join(MOK_FOLDER, "acpi_tables.bin"),
            "rsdp": os.path.join(MOK_FOLDER, "rsdp.bin"),
            "table_loader": os.path.join(MOK_FOLDER, "table_loader.bin"),
            "boot_order": os.path.join(MOK_FOLDER, "BootOrder.bin"),
            "path_boot_xxxx": os.path.join(MOK_FOLDER),
        },
        "direct": {
            "kernel": f"{kernel}",
            "initrd": f"{initrd}",
            "cmdline": f"{cmdline}",
        },
    }
    # print to temporary file and return the file path
    # Open temporary file in text mode so json.dump can write str (not bytes).
    with tempfile.NamedTemporaryFile(
        delete=False, mode="w", encoding="utf-8"
    ) as tmp_file:
        json.dump(config, tmp_file)
        return tmp_file.name


def calculate_tdx_measurement(metadata_file):
    command = [
        os.path.join(
            paths.get_images_folder("tdx"),
            "tdx-measure",
            "cli",
            "target",
            "release",
            "tdx-measure",
        ),
        "--two-pass-add-pages",
        metadata_file,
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
