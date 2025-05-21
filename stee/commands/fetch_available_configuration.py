from utils.ssh import resolve_host_config, execute_remote_command
from utils.configuration_file import ConfigurationFile
from stee import CONF_FOLDER, CPS_STEE_FOLDER, CSP_CONFIGURATION_FILE_NAME
import os
import toml

def fetch_available_configuration(step_name, default=False):
    """
    Fetch available configuration information from a remote machine and update the configuration TOML file.

    Args:
        step_name (str): The step name used to identify the right configuration folder in CONF_FOLDER. This folder contains the conf.toml file.
        default (bool): If True, automatically select the first option for each list without user interaction.
    
    This function connects to a remote machine using SSH, retrieves the available configuration details,
    and updates the local configuration file with the selected options. It prompts the user to choose from available
    options for hardware type, VM settings, and launch configurations. If the `default` parameter is set to True,
    the function will automatically select the first option for each list without user interaction.

    Returns:
        None: The function updates the configuration file in place and does not return any value.
    """

    # Define the path to the configuration file
    config_file_path = os.path.join(CONF_FOLDER, step_name, "conf.toml")

    # Load the configuration file
    config = ConfigurationFile(config_file_path)
    ssh_config = config.get_ssh_config()

    # Extract SSH configuration details
    ssh_config_path = ssh_config.get("path")
    host_name = ssh_config.get("host")
    home_folder = ssh_config.get("home")

    if not ssh_config_path or not host_name or not home_folder:
        print("SSH configuration is incomplete. Ensure 'path', 'host', and 'home' are set in the TOML file. Maybe you need to run 'stee init' first?")
        return

    # Resolve the host configuration
    host_cfg = resolve_host_config(ssh_config_path, host_name)
    user = host_cfg.get('user')

    # Fetch the available configuration from the remote machine
    remote_configuration_path = f"{CPS_STEE_FOLDER}{user}/{CSP_CONFIGURATION_FILE_NAME}"
    command = f"cat {remote_configuration_path}"
    output = execute_remote_command(ssh_config_path, host_name, command)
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
    for key in ["type", "ip_address"]:
        value = network_section.get(key)
        if value is not None:
            config.data["launch"]["network"][key] = choose_option(f"launch.network.{key}", value)

    # Save the updated configuration
    config._write()
    print(f"Configuration updated in {config_file_path}")

    # # Get the IP address from the config (after update)
    # launch_network = config.data.get("launch", {}).get("network", {})
    # ip_address = launch_network.get("ip_address")
    # if ip_address:
    #     ssh_config_block = (
    #         f"\nHost {step_name}\n"
    #         f"    HostName {ip_address}\n"
    #         f"    User ubuntu\n"
    #         f"    ProxyJump {ssh_config.get('host')}\n"
    #         f"    IdentityFile ~/.ssh/id_ed25519\n"
    #         f"    IdentitiesOnly yes\n"
    #         f"    ForwardAgent no\n"
    #         f"    StrictHostKeyChecking no\n"
    #     )
    #     with open(ssh_config_path, "a") as ssh_conf:
    #         ssh_conf.write(ssh_config_block)
    #     print(f"SSH config for '{step_name}' appended to {ssh_config_path}")
    # else:
    #     print("Warning: No 'ip_address' found in launch.network, SSH config not updated.")