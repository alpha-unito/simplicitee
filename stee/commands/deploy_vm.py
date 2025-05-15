import os
import toml
import subprocess
import socket
from time import sleep
from utils.configuration_file import ConfigurationFile
from utils.ssh import connect_with_jump_chain
from stee import CONF_FOLDER

def move_vm(step_name):
    # Define paths to the required files
    step_folder = os.path.join(CONF_FOLDER, step_name)
    image_folder = os.path.join(step_folder, "image")
    conf_file_path = os.path.join(step_folder, "conf.toml")

    # Paths to the files to be copied
    files_to_copy = {
        "encrypted.qcow2": os.path.join(image_folder, "encrypted.qcow2"),
        "vmlinuz-6.9.0-snp-guest-a38297e3fb01": os.path.join(image_folder, "vmlinuz-6.9.0-snp-guest-a38297e3fb01"),
        "initramfs.cpio.gz": os.path.join(image_folder, "initramfs.cpio.gz"),
        "OVMF": os.path.join(image_folder, "OVMF"),
    }

    # Load the configuration file
    config = ConfigurationFile(conf_file_path)
    ssh_config = config.get_ssh_config()

    # Extract SSH configuration details
    ssh_config_path = ssh_config.get("path")
    host_name = ssh_config.get("host")
    remote_home = ssh_config.get("home")

    if not ssh_config_path or not host_name or not remote_home:
        raise ValueError("SSH configuration is incomplete. Ensure 'path', 'host', and 'home' are set in the TOML file.")

    # Establish SSH connection
    try:
        print(f"Connecting to remote host {host_name}...")
        client = connect_with_jump_chain(ssh_config_path, host_name)
        sftp = client.open_sftp()

        # Ensure the remote directory exists
        remote_folder = os.path.join(remote_home, step_name)
        try:
            sftp.mkdir(remote_folder)
        except IOError:
            print(f"Remote folder {remote_folder} already exists.")

        # Copy each file to the remote machine
        for file_name, local_path in files_to_copy.items():
            if not os.path.exists(local_path):
                raise FileNotFoundError(f"Required file not found: {local_path}")
            remote_path = os.path.join(remote_folder, file_name)
            print(f"Copying {local_path} to {remote_path}...")
            sftp.put(local_path, remote_path)
        print("All files successfully copied to the remote machine.")

    except Exception as e:
        print(f"Error during deployment: {e}")
    finally:
        if 'sftp' in locals():
            sftp.close()
        if 'client' in locals():
            client.close()


def create_vm_configuration_file(step_name):
    """
    Create a VM configuration file based on a template and populate it with values
    from the step's configuration file.

    Args:
        step_name (str): The step name used to identify the configuration folder in CONF_FOLDER.
    """
    # Define paths
    step_folder = os.path.join(CONF_FOLDER, step_name)
    image_folder = os.path.join(step_folder, "image")
    conf_file_path = os.path.join(step_folder, "conf.toml")
    template_path = os.path.join(os.path.dirname(__file__), "../../utils/conf_examples/vm-config-template.toml")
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

    # Write the populated configuration to the output file
    os.makedirs(image_folder, exist_ok=True)
    with open(output_path, "w") as output_file:
        toml.dump(template_data, output_file)

    print(f"VM configuration file created at: {output_path}")
    return output_path

# ssh -N -L 9000:192.168.122.101:80 santis-2.maas
def start_ssh_tunnel(step_name, remote_port=80):
    """
    Start an SSH tunnel in the background to a remote machine.

    Args:
        step_name (str): The step name used to identify the configuration folder in CONF_FOLDER.
        remote_port (int): The port on the remote machine to forward (default is 80).
    """
    # Define paths
    conf_file_path = os.path.join(CONF_FOLDER, step_name, "conf.toml")

    # Load the configuration file
    config = ConfigurationFile(conf_file_path)
    ssh_config = config.get_ssh_config()
    network_config = config.data.get("launch", {}).get("network", {})

    # Extract SSH and network configuration details
    ssh_config_path = ssh_config.get("path")
    remote_host = ssh_config.get("host")
    remote_ip = network_config.get("ip_address")

    if not ssh_config_path or not remote_host or not remote_ip:
        raise ValueError("SSH or network configuration is incomplete. Ensure 'path', 'host', and 'ip_address' are set in the TOML file.")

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
        step_name (str): The step name used to identify the configuration folder in CONF_FOLDER.
    """
    # Define the path to the configuration file
    conf_file_path = os.path.join(CONF_FOLDER, step_name, "conf.toml")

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
    ovmf_file = vm_config.get("ovmf_file")
    kernel_file = vm_config.get("kernel_file")
    initrd_file = vm_config.get("initrd_file")
    kernel_cmdline = vm_config.get("kernel_cmdline")

    if not all([ssh_config_path, remote_host, remote_home, hypervisor, memory, vcpu_count, ovmf_file, kernel_file, initrd_file, kernel_cmdline]):
        raise ValueError("Configuration is incomplete. Ensure all required fields are set in the TOML file.")

    # Construct the command to launch the VM
    command = (
        f"{hypervisor} -enable-kvm -cpu EPYC-v4 -machine q35 -smp {vcpu_count} -m {memory}M -no-reboot "
        f"-bios {remote_home}{step_name}/{ovmf_file} "
        f"-netdev bridge,id=vmnic1,br=virbr0 "
        f"-device virtio-net-pci,disable-legacy=on,iommu_platform=true,netdev=vmnic1,romfile=,mac=52:54:00:12:34:57 "
        f"-drive file={remote_home}{step_name}/encrypted.qcow2,if=none,id=disk0,format=qcow2 "
        f"-device virtio-scsi-pci,id=scsi0,disable-legacy=on,iommu_platform=true "
        f"-device scsi-hd,drive=disk0,bootindex=1 "
        f"-machine memory-encryption=sev0,vmport=off "
        f"-object memory-backend-memfd,id=ram1,size={memory}M,share=true,prealloc=false "
        f"-machine memory-backend=ram1 "
        f"-object sev-snp-guest,id=sev0,policy=0x30000,cbitpos=51,reduced-phys-bits=1,kernel-hashes=on "
        f"-kernel {remote_home}{step_name}/{kernel_file} "
        f"-append \"{kernel_cmdline}\" "
        f"-initrd {remote_home}{step_name}/{initrd_file} "
        f"-vga none -daemonize"
    )

    print (f"Command to launch VM: {command}")
    exit()
    # Execute the command on the remote host
    try:
        print(f"Launching VM on remote host {remote_host}...")
        subprocess.run(
            ["ssh", "-F", ssh_config_path, remote_host, command],
            check=True
        )
        print("VM launched successfully.")
    except subprocess.CalledProcessError as e:
        print(f"Error launching VM: {e}")

# /home/ubuntu/simplicitee/utils/attestation/target/debug/client --server-url http:127.0.0.1:9000 --disk-key 1234 --vm-definition /home/ubuntu/simplicitee/utils/attestation/examples/vm-config.toml
def attest_vm(step_name, local_port, password, vm_config_file_path):
    """
    Attest the VM using the client binary.

    Args:
        step_name (str): The step name used to identify the configuration folder in CONF_FOLDER.
        local_port (int): The local port used for the SSH tunnel.
        password (str): The disk key for attestation.
        vm_config_file_path (str): The path to the VM configuration file.
    """
    # Define the path to the client binary
    client_binary_path = os.path.join(os.path.dirname(__file__), "../../utils/attestation/target/debug/client")

    # Construct the command to run the client binary
    command = [
        client_binary_path,
        f"--server-url", f"http://127.0.0.1:{local_port}",
        f"--disk-key", password,
        f"--vm-definition", vm_config_file_path
    ]

    try:
        # Execute the attestation command
        print(f"Running attestation command: {' '.join(command)}")
        subprocess.run(command, check=True)
        print("VM attestation completed successfully.")
    except subprocess.CalledProcessError as e:
        print(f"Error during VM attestation: {e}")

def deploy_vm(step_name, password):
    """
    Deploy VM files to a remote machine.

    Args:
        step_name (str): The step name used to identify the configuration folder in CONF_FOLDER.
        password (str): Password for authentication or encryption.
    """
    # move_vm(step_name)
    vm_config_file_path = create_vm_configuration_file(step_name)
    local_port, process = start_ssh_tunnel(step_name)
    # launch_remote_vm(step_name)
    attest_vm(step_name, local_port, password, vm_config_file_path)
    stop_ssh_tunnel(process)
