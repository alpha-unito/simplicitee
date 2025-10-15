from simplicitee.utils.ssh import resolve_host_config, execute_remote_command
from simplicitee.utils.configuration_file import *
from simplicitee import SIMPLICITEE_STEPS_FOLDER, SIMPLICITEE_STEP_CONF_FILENAME, CPS_STEE_FOLDER, CSP_CONFIGURATION_FILE_NAME
import os
import toml

def fetch_available_configuration(step_name, default=False):
    """
    Fetch available configuration information from a remote machine and update the configuration TOML file.

    Args:
        step_name (str): The step name used to identify the right configuration folder in SIMPLICITEE_STEPS_FOLDER. This folder contains the conf.toml file.
        default (bool): If True, automatically select the first option for each list without user interaction.
    
    This function connects to a remote machine using SSH, retrieves the available configuration details,
    and updates the local configuration file with the selected options. It prompts the user to choose from available
    options for hardware type, VM settings, and launch configurations. If the `default` parameter is set to True,
    the function will automatically select the first option for each list without user interaction.

    Returns:
        None: The function updates the configuration file in place and does not return any value.
    """

    # Define the path to the configuration file
    config_file_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name, SIMPLICITEE_STEP_CONF_FILENAME)

    # Load the configuration file
    mgr = ConfigManager(config_file_path)
    cfg = mgr.load()
    if not cfg.remote_config.ssh_config_path or not cfg.remote_config.ssh_hostname or not cfg.remote_config.remote_home:
        print("SSH configuration is incomplete. Ensure 'ssh_config_path', 'ssh_hostname', and 'remote_home' are set in the TOML file. Maybe you need to run 'stee init' first?")
        return

    # Resolve the host configuration
    host_cfg = resolve_host_config(cfg.remote_config.ssh_config_path, cfg.remote_config.ssh_hostname)
    user = host_cfg.get('user')

    # Fetch the available configuration from the remote machine
    remote_configuration_path = f"{CPS_STEE_FOLDER}{user}/{CSP_CONFIGURATION_FILE_NAME}"
    command = f"ls -la"
    output = execute_remote_command(cfg.remote_config.ssh_config_path, cfg.remote_config.ssh_hostname, command)
    
    available_config = toml.loads(output)

    # Helper to choose from list or return the value
    def choose_option(key, options):
        if isinstance(options, list):
            if default:
                return options[0]
            print(f"Multiple options available for '{key}':")
            for idx, opt in enumerate(options):
                print(f"  [{idx}] {opt}")
            while True:
                try:
                    choice = int(input(f"Select an option for '{key}' [0-{len(options)-1}]: "))
                    if 0 <= choice < len(options):
                        return options[choice]
                except Exception:
                    pass
                print("Invalid selection. Please try again.")
        else:
            return options

    # Update hardware type
    hardware_type = available_config.get("hardware", {}).get("type")
    if hardware_type:
        config.data["hardware"]["type"] = choose_option("hardware.type", hardware_type)

    # Update VM section
    vm_section = available_config.get("vm", {})
    for key in ["cpu_family", "vcpu_count", "guest_policy", "kernel_cmdline"]:
        value = vm_section.get(key)
        if value is not None:
            config.data["vm"][key] = choose_option(f"vm.{key}", value)

    # Update launch section
    launch_section = available_config.get("launch", {})
    for key in ["hypervisor", "memory"]:
        value = launch_section.get(key)
        if value is not None:
            config.data["launch"][key] = choose_option(f"launch.{key}", value)

    # Update launch.network section
    network_section = launch_section.get("network", {})
    for key in ["type"]:
        value = network_section.get(key)
        if value is not None:
            config.data["launch"]["network"][key] = choose_option(f"launch.network.{key}", value)

    # Save the updated configuration
    config._write()
    print(f"Configuration updated in {config_file_path}")