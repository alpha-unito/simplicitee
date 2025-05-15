import os
import toml
from stee import CONF_FOLDER

class ConfigurationFile:
    """
    A class to manage a TOML configuration file with the following structure:

    [ssh_config]
    path = STRING
    host = STRING
    home = STRING

    [hardware]
    types = [LIST of STRING]

    [vm]
    cpu_family = STRING
    vcpu_count = INTEGER
    ovmf_file = STRING
    kernel_file = STRING
    initrd_file = STRING
    kernel_cmdline = STRING
    guest_policy = INTEGER

    [launch]
    hypervisor = STRING
    memory = INTEGER

    [launch.network]
    type = STRING
    ip_address = STRING
    """

    def __init__(self, file_name):
        """
        Initialize the ConfigurationFile object.

        Args:
            file_name (str): Name of the TOML file in CONF_FOLDER.
        """
        self.file_path = os.path.join(CONF_FOLDER, file_name)
        if not os.path.exists(self.file_path):
            # Initialize the file with default structure if it doesn't exist
            self.data = {
                "ssh_config": {"path": "", "host": "", "home": ""},
                "hardware": {"types": []},
                "vm": {
                    "cpu_family": "",
                    "ovmf_file": "",
                    "vcpu_count": 0,
                    "kernel_file": "",
                    "initrd_file": "",
                    "kernel_cmdline": "",
                    "guest_policy": 0
                },
                "launch": {
                    "hypervisor": "",
                    "memory": 0,
                    "network": {
                        "type": "",
                        "ip_address": ""
                    }
                }
            }
            self._write()
        else:
            self.data = self._read()

    def _read(self):
        """
        Read and parse the TOML file.

        Returns:
            dict: Parsed TOML data.
        """
        with open(self.file_path, 'r') as f:
            return toml.load(f)

    def _write(self):
        """
        Write the current data to the TOML file.
        """
        with open(self.file_path, 'w') as f:
            toml.dump(self.data, f)

    # SSH Configuration Methods
    def get_ssh_config(self):
        """
        Get the SSH configuration.

        Returns:
            dict: The [ssh_config] section of the TOML file.
        """
        return self.data.get("ssh_config", {})

    def set_ssh_config(self, path, host, home):
        """
        Set the SSH configuration.

        Args:
            path (str): Path to the SSH configuration file.
            host (str): Host name.
            home (str): Home directory.
        """
        self.data["ssh_config"] = {"path": path, "host": host, "home": home}
        self._write()

    # Hardware Configuration Methods
    def get_hardware_types(self):
        """
        Get the list of hardware types.

        Returns:
            list: The [hardware.types] list from the TOML file.
        """
        return self.data.get("hardware", {}).get("types", [])

    def add_hardware_type(self, hardware_type):
        """
        Add a hardware type to the list.

        Args:
            hardware_type (str): Hardware type to add.
        """
        if "hardware" not in self.data:
            self.data["hardware"] = {"types": []}
        if hardware_type not in self.data["hardware"]["types"]:
            self.data["hardware"]["types"].append(hardware_type)
        self._write()

    def remove_hardware_type(self, hardware_type):
        """
        Remove a hardware type from the list.

        Args:
            hardware_type (str): Hardware type to remove.
        """
        if "hardware" in self.data and hardware_type in self.data["hardware"]["types"]:
            self.data["hardware"]["types"].remove(hardware_type)
        self._write()

    # VM Configuration Methods
    def get_vm_config(self):
        """
        Get the VM configuration.

        Returns:
            dict: The [vm] section of the TOML file.
        """
        return self.data.get("vm", {})

    def set_vm_config(self, cpu_family, vcpu_count, ovmf_file, kernel_file, initrd_file, kernel_cmdline):
        """
        Set the VM configuration.

        Args:
            cpu_family (str): CPU family for the VM.
            vcpu_count (int): Number of virtual CPUs.
            ovmf_file (str): Path to the OVMF file.
            kernel_file (str): Path to the kernel file.
            initrd_file (str): Path to the initrd file.
            kernel_cmdline (str): Kernel command line arguments.
            guest_policy (int): Guest policy for the VM.
        """
        self.data["vm"] = {
            "cpu_family": cpu_family,
            "vcpu_count": vcpu_count,
            "ovmf_file": ovmf_file,
            "kernel_file": kernel_file,
            "initrd_file": initrd_file,
            "kernel_cmdline": kernel_cmdline,
            "guest_policy": guest_policy,
        }
        self._write()

    def get_vm_cpu_family(self):
        """
        Get the VM CPU family.

        Returns:
            str: The [vm].cpu_family value.
        """
        return self.data.get("vm", {}).get("cpu_family", "")

    def get_vm_ovmf_file(self):
        """
        Get the VM OVMF file path.

        Returns:
            str: The [vm].ovmf_file value.
        """
        return self.data.get("vm", {}).get("ovmf_file", "")

    def get_vm_vcpu_count(self):
        """
        Get the VM vCPU count.

        Returns:
            int: The [vm].vcpu_count value.
        """
        return self.data.get("vm", {}).get("vcpu_count", 0)

    def get_vm_kernel_file(self):
        """
        Get the VM kernel file path.

        Returns:
            str: The [vm].kernel_file value.
        """
        return self.data.get("vm", {}).get("kernel_file", "")

    def get_vm_initrd_file(self):
        """
        Get the VM initrd file path.

        Returns:
            str: The [vm].initrd_file value.
        """
        return self.data.get("vm", {}).get("initrd_file", "")

    def get_vm_kernel_cmdline(self):
        """
        Get the VM kernel command line arguments.

        Returns:
            str: The [vm].kernel_cmdline value.
        """
        return self.data.get("vm", {}).get("kernel_cmdline", "")

    def get_vm_guest_policy(self):
        """
        Get the VM guest policy.

        Returns:
            int: The [vm].guest_policy value.
        """
        return self.data.get("vm", {}).get("guest_policy", 0)

    # Launch Configuration Methods
    def get_launch_config(self):
        """
        Get the launch configuration.

        Returns:
            dict: The [launch] section of the TOML file.
        """
        return self.data.get("launch", {})
    def set_launch_config(self, hypervisor, memory, network_type, ip_address):
        """
        Set the launch configuration.
        Args:
            hypervisor (str): Hypervisor type.
            memory (int): Memory size in MB.
            network_type (str): Network type.
            ip_address (str): IP address for the VM.
        """
        self.data["launch"] = {
            "hypervisor": hypervisor,
            "memory": memory,
            "network": {
                "type": network_type,
                "ip_address": ip_address
            }
        }
        self._write()
        
    def get_launch_hypervisor(self):
        """
        Get the launch hypervisor type.
        Returns:
            str: The [launch].hypervisor value.
        """
        return self.data.get("launch", {}).get("hypervisor", "")

    def get_launch_memory(self):
        """
        Get the launch memory size.
        Returns:
            int: The [launch].memory value.
        """
        return self.data.get("launch", {}).get("memory", 0)

    def get_launch_network_type(self):
        """
        Get the launch network type.
        Returns:
            str: The [launch.network].type value.
        """
        return self.data.get("launch", {}).get("network", {}).get("type", "")

    def get_launch_network_ip_address(self):
        """
        Get the launch network IP address.
        Returns:
            str: The [launch.network].ip_address value.
        """
        return self.data.get("launch", {}).get("network", {}).get("ip_address", "")

    # Utility Method
    def print_file(self):
        """
        Print the contents of the TOML file.

        Returns:
            None
        """
        print(toml.dumps(self.data))