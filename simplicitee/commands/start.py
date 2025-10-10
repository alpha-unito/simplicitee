import os
import toml
import subprocess
import socket
import re
import asyncio
# from simplicitee.utils.configuration_file import ConfigurationFile
from simplicitee.utils.ssh import connect_with_jump_chain, resolve_host_config, execute_remote_command
from simplicitee import SIMPLICITEE_STEPS_FOLDER, IMAGE_FOLDER, PROJECT_ROOT, CPS_STEE_FOLDER
from simplicitee.commands.stop import execute_on_vm

def create_vm_configuration_file(step_name):
    """
    Create a VM configuration file based on a template and populate it with values
    from the step's configuration file.

    Args:
        step_name (str): The step name used to identify the configuration folder in SIMPLICITEE_STEPS_FOLDER.
    """
    # Define paths
    step_folder = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name)
    image_folder = os.path.join(step_folder, IMAGE_FOLDER)
    conf_file_path = os.path.join(step_folder, "conf.toml")
    template_path = os.path.join(PROJECT_ROOT, "utils", "conf_examples", "vm-config-template.toml")
    output_path = os.path.join(image_folder, "vm-config.toml")

    # Load the template
    with open(template_path, "r") as template_file:
        template_data = toml.load(template_file)

    # Load the step's configuration file
    config = ConfigurationFile(conf_file_path)
    vm_config = config.get_vm_config()

    # Substitute values in the template
    template_data["host_cpu_family"] = vm_config.get("cpu_family", "")
    template_data["vcpu_count"] = vm_config.get("vcpu_count", 0)
    template_data["ovmf_file"] = os.path.join(image_folder, vm_config.get("ovmf_file"))
    template_data["kernel_file"] = os.path.join(image_folder, vm_config.get("kernel_file"))
    template_data["initrd_file"] = os.path.join(image_folder, vm_config.get("initrd_file"))
    template_data["kernel_cmdline"] = vm_config.get("kernel_cmdline", "")
    template_data["guest_policy"] = vm_config.get("guest_policy", 0)

    # Write the populated configuration to the output file
    os.makedirs(image_folder, exist_ok=True)
    with open(output_path, "w") as output_file:
        toml.dump(template_data, output_file)

    print(f"VM configuration file created at: {output_path}")
    return output_path

def start_ssh_tunnel(step_name, remote_port=80):
    """
    Start an SSH tunnel in the background to a remote machine.

    Args:
        step_name (str): The step name used to identify the configuration folder in SIMPLICITEE_STEPS_FOLDER.
        remote_port (int): The port on the remote machine to forward (default is 80).
    
    Returns:
        tuple: A tuple containing the local port and the subprocess.Popen object for the SSH tunnel.
    """
    # Define paths
    conf_file_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name, "conf.toml")

    # Load the configuration file
    config = ConfigurationFile(conf_file_path)
    ssh_config = config.get_ssh_config()
    network_config = config.data.get("launch", {}).get("network", {})

    # Extract SSH and network configuration details
    ssh_config_path = ssh_config.get("path")
    remote_host = ssh_config.get("host")

    # Set launch.network.ip_address and launch.network.mac_address by executing remote script
    host_cfg = resolve_host_config(ssh_config_path, remote_host)
    user = host_cfg.get('user')
    get_ip_script_path = f"{CPS_STEE_FOLDER}{user}/.get_ip.sh"
    get_ip_command = f"bash {get_ip_script_path}"
    mac_ip_output = execute_remote_command(ssh_config_path, remote_host, get_ip_command).strip()
    # in mac ip_output is like 52:54:00:12:34:58 192.168.122.102 split in mac and ip
    mac_output = mac_ip_output.split(" ")[0]
    ip_output = mac_ip_output.split(" ")[1]
    # Check for error or invalid IP address
    ip_regex = r"^(?:[0-9]{1,3}\.){3}[0-9]{1,3}$"
    if ip_output.lower().startswith("error") or not re.match(ip_regex, ip_output):
        print(f"Failed to get valid IP address: {ip_output}")
        return False
    config.data.setdefault("launch", {}).setdefault("network", {})["ip_address"] = ip_output
    config.data.setdefault("launch", {}).setdefault("network", {})["mac_address"] = mac_output
    config._write()

    remote_ip = ip_output

    if not ssh_config_path or not remote_host or not remote_ip:
        print("SSH or network configuration is incomplete. Ensure 'path', 'host', and 'ip_address' are set in the TOML file.")
        return None, None

    # Find an available local port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('', 0))
        local_port = s.getsockname()[1]

    # Build the SSH tunnel command
    ssh_command = [
        "ssh", "-N", "-L", f"{local_port}:{remote_ip}:{remote_port}",
        "-F", ssh_config_path, remote_host
    ]
    
    try:
        # Start the SSH tunnel in the background
        print(f"Starting SSH tunnel: localhost:{local_port} -> {remote_ip}:{remote_port} via {remote_host}")
        process = subprocess.Popen(ssh_command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f"SSH tunnel established on local port {local_port}.")
        return local_port, process
    except Exception as e:
        print(f"Error starting SSH tunnel: {e}")
        return None, None

def stop_ssh_tunnel(process):
    """
    Stop the SSH tunnel.

    Args:
        process (subprocess.Popen): The process object representing the SSH tunnel.
    """
    if process:
        process.terminate()
        process.wait()
        print("SSH tunnel stopped.")

def launch_remote_vm(step_name):
    """
    Launch a VM on the remote host based on the configuration file.

    Args:
        step_name (str): The step name used to identify the configuration folder in SIMPLICITEE_STEPS_FOLDER.
    """
    # Define the path to the configuration file
    conf_file_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name, "conf.toml")

    # Load the configuration file
    config = ConfigurationFile(conf_file_path)
    ssh_config = config.get_ssh_config()
    vm_config = config.get_vm_config()
    launch_config = config.data.get("launch", {})

    # Extract required configuration details
    ssh_config_path = ssh_config.get("path")
    remote_host = ssh_config.get("host")
    remote_home = ssh_config.get("home")
    hypervisor = launch_config.get("hypervisor")
    memory = launch_config.get("memory")
    vcpu_count = vm_config.get("vcpu_count")
    ovmf_file = os.path.basename(vm_config.get("ovmf_file"))
    kernel_file = os.path.basename(vm_config.get("kernel_file"))
    initrd_file = os.path.basename(vm_config.get("initrd_file"))
    kernel_cmdline = vm_config.get("kernel_cmdline")
    mac_output = config.data.get("launch", {}).get("network", {}).get("mac_address")

    if not all([ssh_config_path, remote_host, remote_home, hypervisor, memory, vcpu_count, ovmf_file, kernel_file, initrd_file, kernel_cmdline]):
        print("Configuration is incomplete. Ensure all required fields are set in the TOML file.")
        return False

    # Construct the command to launch the VM
    command = (
        f"{hypervisor} -enable-kvm -cpu EPYC-v4 -machine q35 -smp {vcpu_count} -m {memory}M -no-reboot "
        f"-bios {remote_home}/{step_name}/{ovmf_file} "
        f"-netdev bridge,id=vmnic1,br=virbr0 "
        f"-device virtio-net-pci,disable-legacy=on,iommu_platform=true,netdev=vmnic1,romfile=,mac={mac_output} "
        f"-drive file={remote_home}/{step_name}/encrypted.qcow2,if=none,id=disk0,format=qcow2 "
        f"-device virtio-scsi-pci,id=scsi0,disable-legacy=on,iommu_platform=true "
        f"-device scsi-hd,drive=disk0,bootindex=1 "
        f"-machine memory-encryption=sev0,vmport=off "
        f"-object memory-backend-memfd,id=ram1,size={memory}M,share=true,prealloc=false "
        f"-machine memory-backend=ram1 "
        f"-object sev-snp-guest,id=sev0,policy=0x30000,cbitpos=51,reduced-phys-bits=1,kernel-hashes=on "
        f"-kernel {remote_home}/{step_name}/{kernel_file} "
        f"-append \"{kernel_cmdline}\" "
        f"-initrd {remote_home}/{step_name}/{initrd_file} "
        f"-vga none -daemonize"
    )

    print (f"Command to launch VM: {command}")

    # Execute the command on the remote host
    try:
        print(f"Launching VM on remote host {remote_host}...")
        subprocess.run(
            ["ssh", "-F", ssh_config_path, remote_host, command],
            check=True
        )
        print("VM launched successfully.")
        return True
    except subprocess.CalledProcessError as e:
        print(f"Error launching VM: {e}")

def attest_vm(step_name, local_port, password, vm_config_file_path):
    """
    Attest the VM using the client binary.

    Args:
        step_name (str): The step name used to identify the configuration folder in SIMPLICITEE_STEPS_FOLDER.
        local_port (int): The local port used for the SSH tunnel.
        password (str): The disk key for attestation.
        vm_config_file_path (str): The path to the VM configuration file.
    """
    # Define the path to the client binary
    client_binary_path = os.path.join(PROJECT_ROOT, "utils", "attestation", "target", "debug", "client")

    # Construct the command to run the client binary
    command = [
        client_binary_path,
        f"--server-url", f"http://127.0.0.1:{local_port}",
        f"--disk-key", password,
        f"--vm-definition", vm_config_file_path
    ]

    try:
        print(f"Running attestation command: {' '.join(command)}")
        subprocess.run(command, check=True)
        print("VM attestation completed successfully.")
    except subprocess.CalledProcessError as e:
        print(f"Error during VM attestation: {e}")

async def deploy_vm(step_name, password):
    """
    Deploy VM files to a remote machine.

    Args:
        step_name (str): The step name used to identify the configuration folder in SIMPLICITEE_STEPS_FOLDER.
        password (str): Password for authentication or encryption.
    """
    vm_config_file_path = create_vm_configuration_file(step_name)
    local_port, process = start_ssh_tunnel(step_name)
    if local_port is None or process is None:
        print("Failed to start SSH tunnel. Exiting deployment.")
        return
    if not launch_remote_vm(step_name):
        print("Failed to launch remote VM. Exiting deployment.")
        return
    attest_vm(step_name, local_port, password, vm_config_file_path)
    stop_ssh_tunnel(process)

    print("Checking if VM is reachable...")
    _ , result = await execute_on_vm(step_name, ["hostname"], test=True)
    if result == 0:
        print("VM is reachable via SSH.")
    else:
        print("VM is NOT reachable via SSH.")
