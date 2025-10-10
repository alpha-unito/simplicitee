import subprocess
import tempfile
import os
import shutil
import threading
import time
from simplicitee import SIMPLICITEE_STEPS_FOLDER, IMAGE_FOLDER

def create_seed_iso(user_data, meta_data, iso_path):
    """
    Create a cloud-init ISO containing user-data and meta-data.

    Args:
        user_data (str): Path to the user-data file.
        meta_data (str): Path to the meta-data file.
        iso_path (str): Path to the output ISO file.
    """
    with tempfile.TemporaryDirectory() as tempdir:
        user_path = os.path.join(tempdir, "user-data")
        meta_path = os.path.join(tempdir, "meta-data")

        shutil.copy(user_data, user_path)
        shutil.copy(meta_data, meta_path)
        mkisofs_cmd = "genisoimage" if os.name == 'posix' else "mkisofs"
        subprocess.run([
            mkisofs_cmd,
            "-output", iso_path,
            "-volid", "cidata",
            "-joliet",
            "-rock",
            tempdir
        ], check=True)

def tail_cloud_init(log_path):
    """
    Continuously read the log file and print lines containing 'cloud-init'.
    """
    with open(log_path, "r") as f:
        f.seek(0, os.SEEK_END)  # Go to the end of file
        while True:
            line = f.readline()
            if line:
                if "cloud-init" in line:
                    print("[cloud-init]", line.strip())
            else:
                time.sleep(0.5)

def run_vm_and_wait(qcow2_image, seed_iso, ncpu="", memory="4096"):
    """
    Launch a VM with the given qcow2 image and seed ISO, and wait for it to complete.

    Args:
        qcow2_image (str): Path to the qcow2 image.
        seed_iso (str): Path to the seed ISO.

    Returns:
        str: Path to the log file containing the VM output.
    """
    log_file = tempfile.NamedTemporaryFile(delete=False, suffix=".log")
    log_path = log_file.name
    log_file.close()

    cmd = [
        "qemu-system-x86_64",
        "-m", memory,
        "-smp", ncpu,
        "-hda", qcow2_image,
        "-cdrom", seed_iso,
        "-net", "nic",
        "-net", "user",
        "-nographic",
    ]

    print(f"Launching VM... Logs will be saved to {log_path}")

    # Start tailing cloud-init lines in a background thread
    tail_thread = threading.Thread(target=tail_cloud_init, args=(log_path,), daemon=True)
    tail_thread.start()

    with open(log_path, "wb") as log:
        process = subprocess.Popen(
            cmd,
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
        )

        try:
            process.wait()
            print("VM shutdown detected. Cloud-init complete!")
        except KeyboardInterrupt:
            print("Interrupted. Shutting down VM.")
            process.terminate()
            process.wait()

    return log_path

def prepare_image(step_name, ncpu="", memory="4096"):
    """
    Prepare a cloud-init image and launch a VM.

    Args:
        step_name (str): The step name used to identify the configuration folder in CONF_FOLDER.
    """
    # Define paths based on the step_name
    image = f"{CONF_FOLDER}{step_name}/{IMAGE_FOLDER}base_image.qcow2"
    user_data = f"{CONF_FOLDER}{step_name}/{IMAGE_FOLDER}user-data"
    meta_data = f"{CONF_FOLDER}{step_name}/{IMAGE_FOLDER}meta-data"

    # Check if image, user_data and meta_data files exist
    if not os.path.exists(image):
        print(f"Error: image file not found at {image}")
        return
    if not os.path.exists(user_data):
        print(f"Error: user-data file not found at {user_data}")
        return
    if not os.path.exists(meta_data):
        print(f"Error: meta-data file not found at {meta_data}")
        return

    # Create a temporary seed ISO
    print("Creating seed ISO...")
    seed_iso_path = tempfile.mktemp(suffix=".iso")
    create_seed_iso(user_data, meta_data, seed_iso_path)

    # Run the VM and wait for it to complete
    print("Running VM with cloud-init...")
    log_path = run_vm_and_wait(image, seed_iso_path, ncpu=ncpu, memory=memory)
    print(f"VM logs saved to: {log_path}")