import os
import subprocess
import sys
import tempfile
import json
from stee import CONF_FOLDER

def run_command(command, input_data=None):
    """Run a shell command and handle errors."""
    try:
        subprocess.run(command, input=input_data, check=True, text=True)
    except subprocess.CalledProcessError as e:
        print(f"Error: Command '{' '.join(command)}' failed with error: {e}")
        sys.exit(1)

def clean_up(src_folder, dst_folder, src_device, dst_device):
    """Clean up temporary mounts and devices."""
    print("Cleaning up...")
    try:
        if os.path.ismount(src_folder):
            print(f"Unmounting {src_folder}")
            run_command(["sudo", "umount", "-q", src_folder])
        if os.path.ismount(dst_folder):
            print(f"Unmounting {dst_folder}")
            run_command(["sudo", "umount", "-q", dst_folder])
        if os.path.exists("/dev/mapper/luks_root"):
            print("Closing LUKS device")
            run_command(["sudo", "cryptsetup", "luksClose", "luks_root"])
        if src_device:
            print(f"Disconnecting {src_device}")
            run_command(["sudo", "qemu-nbd", "--disconnect", src_device])
        if dst_device:
            print(f"Disconnecting {dst_device}")
            run_command(["sudo", "qemu-nbd", "--disconnect", dst_device])

        # Wait briefly to ensure NBD devices are fully disconnected
        print("Waiting for NBD devices to disconnect...")
        run_command(["sleep", "2"])

        # Unload the NBD module
        print("Unloading NBD module...")
        run_command(["sudo", "modprobe", "-r", "nbd"])
    except Exception as e:
        print(f"Error during cleanup: {e}")

def initialize_nbd(src_image, dst_image):
    """Initialize NBD devices for source and destination images."""
    run_command(["sudo", "modprobe", "nbd", "max_part=8"])
    src_device = "/dev/nbd0"
    dst_device = "/dev/nbd1"
    run_command(["sudo", "qemu-nbd", "--connect", src_device, src_image])
    run_command(["sudo", "qemu-nbd", "--connect", dst_device, dst_image])
    return src_device, dst_device

def create_output_image(src_image, dst_image):
    """Create a new QCOW2 image for the encrypted output."""
    output = subprocess.check_output(
        ["qemu-img", "info", src_image, "--output=json"]
    ).decode()
    info = json.loads(output)  # Parse JSON output
    size_gb = info["virtual-size"] // (1024 ** 3)  # Get size in GB
    run_command(["qemu-img", "create", "-f", "qcow2", dst_image, f"{size_gb}G"])

def find_root_fs_device(src_device):
    """Find the root filesystem device in the source image."""
    output = subprocess.check_output(["sudo", "fdisk", "-l", src_device]).decode()
    for line in output.splitlines():
        if "Linux filesystem" in line:
            return line.split()[0]
    print("Error: Could not find root filesystem.")
    sys.exit(1)

def copy_filesystem(src_folder, dst_folder):
    """Copy the filesystem from source to destination."""
    run_command([
        "sudo", "rsync", "-axHAWXS", "--numeric-ids", "--info=progress2",
        f"{src_folder}/", dst_folder
    ])

def encrypt_vm(step_name, luks_password, output_image=None):
    """Encrypt a QCOW2 image using LUKS."""
    input_image = f"{CONF_FOLDER}{step_name}/image/base_image.qcow2"
    output_image = f"{CONF_FOLDER}{step_name}/image/encrypted.qcow2"

    src_folder = tempfile.mkdtemp()
    dst_folder = tempfile.mkdtemp()
    src_device = dst_device = None

    try:
        print("Creating output image...")
        create_output_image(input_image, output_image)

        print("Initializing NBD module...")
        src_device, dst_device = initialize_nbd(input_image, output_image)

        print("Finding root filesystem...")
        src_root_fs_device = find_root_fs_device(src_device)
        print(f"Root filesystem device: {src_root_fs_device}")

        print("Formatting LUKS...")
        run_command(
            ["sudo", "cryptsetup", "luksFormat", "--type", "luks2", dst_device],
            input_data=f"{luks_password}\n"
        )
        run_command(
            ["sudo", "cryptsetup", "luksOpen", dst_device, "luks_root"],
            input_data=f"{luks_password}\n"
        )

        print("Creating ext4 partition and mounting...")
        run_command(["sudo", "mkfs.ext4", "/dev/mapper/luks_root"])
        run_command(["sudo", "mount", src_root_fs_device, src_folder])
        run_command(["sudo", "mount", "/dev/mapper/luks_root", dst_folder])

        print("Copying filesystem (this may take some time)...")
        copy_filesystem(src_folder, dst_folder)

        print(f"Success! Encrypted disk image created at {output_image}")
    finally:
        clean_up(src_folder, dst_folder, src_device, dst_device)