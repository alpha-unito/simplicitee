# import os
# import subprocess
# import time
# import csv
# import asyncio
# from time import sleep
# from simplicitee.commands.stop import execute_on_vm, teardown_vm
# from simplicitee.commands.start import create_vm_configuration_file, start_ssh_tunnel, stop_ssh_tunnel, launch_remote_vm, attest_vm
# from simplicitee import SIMPLICITEE_STEPS_FOLDER
# # from simplicitee.utils.configuration_file import ConfigurationFile

# def deploy_vm(step_name, password):
#     """
#     Deploy VM files to a remote machine.

#     Args:
#         step_name (str): The step name used to identify the configuration folder in SIMPLICITEE_STEPS_FOLDER.
#         password (str): Password for authentication or encryption.
#     """
#     vm_config_file_path = create_vm_configuration_file(step_name)
#     local_port, process = start_ssh_tunnel(step_name)
#     if local_port is None or process is None:
#         print("Failed to start SSH tunnel. Exiting deployment.")
#         return

#     total_start = time.time()

#     # Measure launch + attest time
#     if not launch_remote_vm(step_name):
#         print("Failed to launch remote VM. Exiting deployment.")
#         return
#     launch_attest_start = time.time()
#     attest_vm(step_name, local_port, password, vm_config_file_path)
#     launch_attest_end = time.time()

#     stop_ssh_tunnel(process)

#     # Retry execute_on_vm to wait for VM boot, measure time
#     exec_on_vm_start = time.time()
#     max_retries = 100
#     delay = 0.1  # seconds
#     for attempt in range(1, max_retries + 1):
#         print(f"Checking if VM is up (attempt {attempt}/{max_retries})...")
#         if not execute_on_vm(step_name, "hostname", test=True):
#             print("VM is not reachable yet.")
#             time.sleep(delay)
#         else:
#             print("VM is up and reachable.")
#             break
#     exec_on_vm_end = time.time()
#     total_end = time.time()

#     unlock_time = (exec_on_vm_end - exec_on_vm_start) * 1000
#     attestation_time = (launch_attest_end - launch_attest_start) * 1000
#     total_time = (total_end - total_start) * 1000

#     print(f"Unlock time: {unlock_time:.0f} milliseconds")
#     print(f"Attestation time: {attestation_time:.0f} milliseconds")
#     print(f"Total time: {total_time:.0f} milliseconds")

#     return {
#         "total_time": f"{total_time:.0f}",
#         "attestation_time": f"{attestation_time:.0f}",
#         "unlock_time": f"{unlock_time:.0f}"
#     }

# def benchmark_vm(step_name, password, iterations=10):
#     """
#     Benchmark VM deployment by running deploy_vm multiple times and collecting timing data.

#     Args:
#         step_name (str): The step name used to identify the configuration folder in SIMPLICITEE_STEPS_FOLDER.
#         password (str): Password for authentication or encryption.
#         iterations (int): Number of times to run the deployment.
#     """
#     results = []
#     for i in range(iterations):
#         print(f"\n--- Benchmark iteration {i+1}/{iterations} ---")
#         # Capture printed times by temporarily overriding print, or better, refactor deploy_vm to return times.
#         # Here, let's refactor deploy_vm to return the times.
#         times = deploy_vm(step_name, password)
#         if times:
#             results.append(times)
#         teardown_vm(step_name)
#         sleep(10)

#     # Write results to CSV
#     # csv_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name, "cvm_boot.csv")
#     # with open(csv_path, "w", newline="") as csvfile:
#     #     writer = csv.DictWriter(csvfile, fieldnames=["total_time", "attestation_time", "unlock_time"])
#     #     writer.writeheader()
#     #     for row in results:
#     #         writer.writerow(row)
#     # print(f"Benchmark results written to {csv_path}")


# async def deploy_non_confidential_vm_test(step_name):
#     """
#     Launch a VM on the remote host based on the configuration file.

#     Args:
#         step_name (str): The step name used to identify the configuration folder in SIMPLICITEE_STEPS_FOLDER.
#     """
#     # Define the path to the configuration file
#     conf_file_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name, "conf.toml")

#     # Load the configuration file
#     config = ConfigurationFile(conf_file_path)
#     ssh_config = config.get_ssh_config()
#     vm_config = config.get_vm_config()
#     launch_config = config.data.get("launch", {})

#     # Extract required configuration details
#     ssh_config_path = ssh_config.get("path")
#     remote_host = ssh_config.get("host")
#     remote_home = ssh_config.get("home")
#     hypervisor = launch_config.get("hypervisor")
#     memory = launch_config.get("memory")
#     vcpu_count = vm_config.get("vcpu_count")
#     ovmf_file = os.path.basename(vm_config.get("ovmf_file"))
#     mac_output = config.data.get("launch", {}).get("network", {}).get("mac_address")

#     if not all([ssh_config_path, remote_host, remote_home, hypervisor, memory, vcpu_count, ovmf_file, mac_output]):
#         print("Configuration is incomplete. Ensure all required fields are set in the TOML file.")
#         return False

#     # Construct the command to launch the VM
#     command = (
#         f"{hypervisor} -enable-kvm -cpu EPYC-v4 -machine q35 -smp {vcpu_count} -m {memory}M -no-reboot "
#         f"-drive if=pflash,format=raw,unit=0,file={remote_home}/{step_name}/{ovmf_file}2 "
#         f"-netdev bridge,id=vmnic1,br=virbr0 "
#         f"-device virtio-net-pci,disable-legacy=on,iommu_platform=true,netdev=vmnic1,romfile=,mac={mac_output} "
#         f"-drive file={remote_home}/{step_name}/base_image.qcow2,if=none,id=disk0,format=qcow2 "
#         f"-device virtio-scsi-pci,id=scsi0,disable-legacy=on,iommu_platform=true "
#         f"-device scsi-hd,drive=disk0,bootindex=1 "
#         f"-vga none -daemonize"
#     )

#     print (f"Command to launch VM: {command}")

#     # Execute the command on the remote host
#     total_start = time.time()
#     try:
#         print(f"Launching VM on remote host {remote_host}...")
#         subprocess.run(
#             ["ssh", "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-F", ssh_config_path, remote_host, command],
#             check=True
#         )
#         print("VM launched successfully.")
#     except subprocess.CalledProcessError as e:
#         print(f"Error launching VM: {e}")
    
#     print("Checking if VM is reachable...")
#     _ , result = await execute_on_vm(step_name, ["hostname"], test=True)
#     if result == 0:
#         print("VM is reachable via SSH.")
#     else:
#         print("VM is NOT reachable via SSH.")

# # def deploy_non_confidential_vm_test(step_name):
# #     """
# #     Launch a VM on the remote host based on the configuration file.

# #     Args:
# #         step_name (str): The step name used to identify the configuration folder in SIMPLICITEE_STEPS_FOLDER.
# #     """
# #     # Define the path to the configuration file
# #     conf_file_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name, "conf.toml")

# #     # Load the configuration file
# #     config = ConfigurationFile(conf_file_path)
# #     ssh_config = config.get_ssh_config()
# #     vm_config = config.get_vm_config()
# #     launch_config = config.data.get("launch", {})

# #     # Extract required configuration details
# #     ssh_config_path = ssh_config.get("path")
# #     remote_host = ssh_config.get("host")
# #     remote_home = ssh_config.get("home")
# #     hypervisor = launch_config.get("hypervisor")
# #     memory = launch_config.get("memory")
# #     vcpu_count = vm_config.get("vcpu_count")
# #     ovmf_file = os.path.basename(vm_config.get("ovmf_file"))
# #     mac_output = config.data.get("launch", {}).get("network", {}).get("mac_address")

# #     if not all([ssh_config_path, remote_host, remote_home, hypervisor, memory, vcpu_count, ovmf_file, mac_output]):
# #         print("Configuration is incomplete. Ensure all required fields are set in the TOML file.")
# #         return False

# #     # Construct the command to launch the VM
# #     command = (
# #         f"{hypervisor} -enable-kvm -cpu EPYC-v4 -machine q35 -smp {vcpu_count} -m {memory}M -no-reboot "
# #         f"-drive if=pflash,format=raw,unit=0,file={remote_home}/{step_name}/{ovmf_file}2 "
# #         f"-netdev bridge,id=vmnic1,br=virbr0 "
# #         f"-device virtio-net-pci,disable-legacy=on,iommu_platform=true,netdev=vmnic1,romfile=,mac={mac_output} "
# #         f"-drive file={remote_home}/{step_name}/base_image.qcow2,if=none,id=disk0,format=qcow2 "
# #         f"-device virtio-scsi-pci,id=scsi0,disable-legacy=on,iommu_platform=true "
# #         f"-device scsi-hd,drive=disk0,bootindex=1 "
# #         f"-vga none -daemonize"
# #     )

# #     print (f"Command to launch VM: {command}")

# #     # Execute the command on the remote host
# #     total_start = time.time()
# #     try:
# #         print(f"Launching VM on remote host {remote_host}...")
# #         subprocess.run(
# #             ["ssh", "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-F", ssh_config_path, remote_host, command],
# #             check=True
# #         )
# #         print("VM launched successfully.")
# #     except subprocess.CalledProcessError as e:
# #         print(f"Error launching VM: {e}")

# #     # Retry execute_on_vm to wait for VM boot
# #     print("Checking if VM is reachable...")
# #     result = asyncio.run(execute_on_vm(step_name, ["hostname"], test=True))
# #     if result == 0:
# #         print("VM is reachable via SSH.")
# #     else:
# #         print("VM is NOT reachable via SSH.")
# #     total_end = time.time()
# #     total_time = (total_end - total_start) * 1000
# #     print(f"Total time: {total_time:.0f} milliseconds")
# #     return {
# #         "total_time": f"{total_time:.0f}",
# #     }

# def benchmark_non_confidential_vm(step_name, iterations=10):
#     """
#     Benchmark VM deployment by running deploy_non_confidential_vm_test multiple times and collecting timing data.

#     Args:
#         step_name (str): The step name used to identify the configuration folder in SIMPLICITEE_STEPS_FOLDER.
#         iterations (int): Number of times to run the deployment.
#     """
#     results = []
#     for i in range(iterations):
#         print(f"\n--- Benchmark iteration {i+1}/{iterations} ---")
#         time = deploy_non_confidential_vm_test(step_name)
#         if time:
#             results.append(time)
#         teardown_vm(step_name)
#         sleep(10)

#     # Write results to CSV
#     # csv_path = os.path.join(SIMPLICITEE_STEPS_FOLDER, step_name, "vm_boot.csv")
#     # with open(csv_path, "w", newline="") as csvfile:
#     #     writer = csv.DictWriter(csvfile, fieldnames=["total_time"])
#     #     writer.writeheader()
#     #     for row in results:
#     #         writer.writerow(row)
#     # print(f"Benchmark results written to {csv_path}")