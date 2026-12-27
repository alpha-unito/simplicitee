import logging
import os
import subprocess
import tempfile
import threading
import time
from collections.abc import Sequence
from shutil import copy2

from simplicitee import STEE_IMAGE_NAME
from simplicitee.utils import get_logger, paths
from simplicitee.utils.configuration_file import ConfigManager
from simplicitee.utils.exception import LocalFileError, ValidationError
from simplicitee.utils.paths import require_tools

log = get_logger("simplicitee", level=logging.INFO)


def create_seed_iso(user_data: str, meta_data: str, iso_path: str) -> None:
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

        copy2(user_data, user_path)
        copy2(meta_data, meta_path)
        mkisofs_cmd = "genisoimage" if os.name == "posix" else "mkisofs"
        subprocess.run(
            [
                mkisofs_cmd,
                "-output",
                iso_path,
                "-volid",
                "cidata",
                "-joliet",
                "-rock",
                tempdir,
            ],
            check=True,
        )


def tail_cloud_init(log_path: str) -> None:
    """
    Continuously read the log file and print lines containing 'cloud-init'.
    """
    with open(log_path) as f:
        f.seek(0, os.SEEK_END)  # Go to the end of file
        while True:
            line = f.readline()
            if line:
                if "cloud-init" in line:
                    log.info(f"[cloud-init] {line.strip()}")
            else:
                time.sleep(0.5)


def run_vm_and_wait(
    qcow2_image: str, seed_iso: str, ncpu: int | str, memory: int | str
) -> str:
    """
    Launch a VM with the given qcow2 image and seed ISO, and wait for it to complete.

    Args:
        qcow2_image (str): Path to the qcow2 image.
        seed_iso (str): Path to the seed ISO.

    Returns:
        str: Path to the log file containing the VM output.
    """
    with tempfile.NamedTemporaryFile(delete=False, suffix=".log") as log_file:
        log_path = log_file.name

    cmd = [
        "qemu-system-x86_64",
        # "-enable-kvm",
        "-m",
        str(memory),
        "-smp",
        str(ncpu),
        "-hda",
        qcow2_image,
        "-cdrom",
        seed_iso,
        "-netdev",
        "user,id=net0,hostfwd=tcp::2222-:22",
        "-device",
        "virtio-net-pci,netdev=net0",
        "-nographic",
    ]

    log.info(
        f"Launching VM... Full logs will be saved to {log_path}. Here will be shown only cloud-init output."
    )

    # Start tailing cloud-init lines in a background thread
    tail_thread = threading.Thread(
        target=tail_cloud_init, args=(log_path,), daemon=True
    )
    tail_thread.start()

    with open(log_path, "wb") as out_f:
        process = subprocess.Popen(
            cmd,
            stdout=out_f,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
        )

        try:
            process.wait()
            log.info("VM shutdown detected. Cloud-init complete")
        except KeyboardInterrupt:
            log.info("Interrupted. Shutting down VM.")
            process.terminate()
            process.wait()

    return log_path


def prepare_image(
    step_name: str,
    ncpu: int,
    memory: int,
    hostname: str,
    username: str,
    ssh_key: str | Sequence[str],
    password: str | None = None,
    proceed_prompt: bool = True,
) -> None:
    """
    Prepare a cloud-init image and launch a VM.

    Args:
        step_name (str): The step name used to identify the configuration folder under the steps folder.
    """
    # External tools required by this command.
    mkisofs_cmd = "genisoimage" if os.name == "posix" else "mkisofs"
    require_tools(mkisofs_cmd, "qemu-system-x86_64")

    # Fetch paths
    step_folder_path = paths.get_step_folder(step_name)
    image = os.path.join(step_folder_path, STEE_IMAGE_NAME)
    user_data = os.path.join(step_folder_path, "user-data")
    meta_data = os.path.join(step_folder_path, "meta-data")

    # Ask confirm to continue remembering that user_data can be modified
    log.info(
        f"Preparing cloud-init image in step '{step_name}' with image at '{image}'"
    )
    if proceed_prompt:
        log.info(
            f"Make sure to review and modify {user_data} file if needed before proceeding."
        )
        proceed = input("Do you want to continue? (y/n): ").strip().lower()
        if proceed != "y":
            log.info("Operation cancelled by user.")
            return

    # Check if image exists
    if not os.path.exists(image):
        raise LocalFileError(f"Image file not found at {image}")

    # Check if ncpu and memory are valid parameters to pass to qemu
    if ncpu <= 0 or memory <= 0:
        raise ValidationError(
            "Invalid ncpu or memory value. They must be positive integers."
        )

    # Support multiple ssh_key values (tuple/list) or a single string
    ssh_key_paths: list[str] = [ssh_key] if isinstance(ssh_key, str) else list(ssh_key)
    ssh_keys = []
    for key_path in ssh_key_paths:
        expanded = os.path.expanduser(key_path)
        if not os.path.exists(expanded):
            raise LocalFileError(f"SSH key file not found at {expanded}")
        with open(expanded) as f:
            key_val = f.read().strip()
            if key_val:
                ssh_keys.append(key_val)

    if not ssh_keys:
        raise ValidationError(
            "No valid SSH key content found in provided ssh_key path(s)"
        )
    # Join multiple keys so they align with the template's list entry
    ssh_key_value = "\n      - ".join(ssh_keys)

    # Update user-data with provided parameters
    with open(user_data) as f:
        user_data_content = f.read()
    # Check if password is defined
    log.info(
        f"Preparing user-data with hostname={hostname}, username={username}, ssh_key(s) provided, password={'set' if password else 'not set'}"
    )
    if password:
        user_data_content = user_data_content.replace("__BOOL_PASSWORD__", "false")
        user_data_content = user_data_content.replace("__PASSWORD__", password)
    else:
        user_data_content = user_data_content.replace("__BOOL_PASSWORD__", "true")
        user_data_content = user_data_content.replace("__PASSWORD__", '""')
    user_data_content = user_data_content.replace("__HOSTNAME__", hostname)
    user_data_content = user_data_content.replace("__USERNAME__", username)
    user_data_content = user_data_content.replace("__SSH_KEY__", ssh_key_value)
    with open(user_data, "w") as f:
        f.write(user_data_content)

    # Create a temporary seed ISO
    log.info("Creating seed ISO.")
    seed_iso_path = tempfile.mktemp(suffix=".iso")
    create_seed_iso(user_data, meta_data, seed_iso_path)

    # Run the VM and wait for it to complete
    log.info("Running VM with cloud-init.")
    log_path = run_vm_and_wait(image, seed_iso_path, ncpu, memory)
    log.info(f"VM logs saved to: {log_path}")

    # Update the username in the config file
    log.info(f"Updating the VM username in config file to '{username}'")
    config_file_path = paths.get_step_config_file(step_name)
    mgr = ConfigManager(config_file_path)
    mgr.load()
    mgr.update("vm.username", username)
