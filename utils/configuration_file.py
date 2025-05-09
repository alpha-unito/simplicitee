import os
import toml
from stee import CONF_FOLDER

class ConfigurationFile:
    """
    A class to manage a TOML configuration file with the following structure:

    [ssh_config]
    path = STRING
    host = STRING

    [hardware]
    types = [LIST of STRING]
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
                "ssh_config": {"path": "", "host": ""},
                "hardware": {"types": []},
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

    def get_ssh_config(self):
        """
        Get the SSH configuration.

        Returns:
            dict: The [ssh_config] section of the TOML file.
        """
        return self.data.get("ssh_config", {})

    def set_ssh_config(self, path, host):
        """
        Set the SSH configuration.

        Args:
            path (str): Path to the SSH configuration file.
            host (str): Host name.
        """
        self.data["ssh_config"] = {"path": path, "host": host}
        self._write()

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

    def print_file(self):
        """
        Print the contents of the TOML file.

        Returns:
            None
        """
        print(toml.dumps(self.data))