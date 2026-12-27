"""TEE-specific image baking and boot-component building."""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path

from simplicitee import (
    STEE_DIRECT_INITRD,
    STEE_DIRECT_KERNEL,
    STEE_SUPPORTED_TEE_TYPES,
)
from simplicitee.commands.setup import devices
from simplicitee.utils import get_logger, paths
from simplicitee.utils.exception import SimpliciTEEError
from simplicitee.utils.paths import require_tools
from simplicitee.utils.ssh import execute_local_command
from simplicitee.version import STEE_VERSION_RUST

log = get_logger("simplicitee", level=logging.INFO)

_NBD_DEVICE = "/dev/nbd1"

# Chroot script shared by all TEEs. ``{kernel}`` and ``{attester}`` are
# substituted per run; ``{sev_guest}`` is an empty string for nocc/tdx and
# enables the sev-guest module for snp.
_CHROOT_TEMPLATE = """\
# Update and install kernel
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get --reinstall install -y linux-image-{kernel} \\
                              linux-modules-{kernel} \\
                              linux-modules-extra-{kernel}
update-initramfs -u -k {kernel}
{sev_guest}
apt-get install -y --no-install-recommends \\
  ca-certificates curl git build-essential pkg-config libssl-dev cmake clang llvm \\
  cryptsetup libbz2-dev zlib1g-dev musl-tools protobuf-compiler

# Install Rust
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
source /root/.cargo/env
cargo --version && rustc --version

# Build guest-components
if [ ! -d /opt/guest-components ]; then
  git clone https://github.com/confidential-containers/guest-components.git /opt/guest-components
fi
cd /opt/guest-components
make clean || true

# attestation agent
cd attestation-agent
make ATTESTER={attester} && make install

# confidential-data-hub
cd /opt/guest-components/confidential-data-hub
make RESOURCE_PROVIDER=kbs && make install

# Create systemd service for unlock_disks.sh
cat > /etc/systemd/system/unlock-disks.service <<'EOF'
[Unit]
Description=Unlock encrypted disks at startup
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=/bin/bash -c 'while [ ! -f /tmp/cmdline.txt ]; do sleep 1; done; exec /opt/guest-conf/unlock_disks.sh'
StandardOutput=append:/run/unlock_disks.log
StandardError=append:/run/unlock_disks.log

[Install]
WantedBy=multi-user.target
EOF

# Make unlock_disks.sh executable
chmod +x /opt/guest-conf/unlock_disks.sh

# Enable the service
systemctl enable unlock-disks.service
"""

_ATTESTER = {"nocc": "none", "snp": "snp-attester", "tdx": "tdx-attester"}
_SEV_GUEST = {
    "nocc": "",
    "snp": "\n# Enable sev-guest module\necho sev-guest > /etc/modules-load.d/sev-guest.conf",
    "tdx": "",
}

_GIT_OVMF_URL = "https://github.com/tianocore/edk2.git"
_EDK2_VERSION = {
    "nocc": "edk2-stable202508",
    "snp": "edk2-stable202502",
    "tdx": "edk2-stable202508",
}
_OVMF_OUTPUT = {
    "nocc": ("OvmfPkg/OvmfPkgX64.dsc", "RELEASE", "OvmfX64"),
    "snp": ("OvmfPkg/AmdSev/AmdSevX64.dsc", "DEBUG", "AmdSev"),
    "tdx": ("OvmfPkg/IntelTdx/IntelTdxX64.dsc", "RELEASE", "IntelTdx"),
}
_MEASURE_REPO = {
    "snp": ("https://github.com/virtee/sev-snp-measure.git", "v0.0.12"),
    "tdx": ("https://github.com/virtee/tdx-measure.git", "v0.0.9"),
}


def _bake_guest(
    tee: str,
    partitions: devices.Partitions,
    mount_root: str,
    mount_paths: list[str],
) -> None:
    """Mount the guest, run the guest-component bake, and extract the kernel."""
    devices.mount_root(partitions, mount_root, mount_paths, logger=log)
    target_kernel = devices.target_kernel_version(mount_root, logger=log)
    log.info("Target kernel inside chroot: %s", target_kernel)

    _write_guest_conf(mount_root)
    chroot_script = _CHROOT_TEMPLATE.format(
        kernel=target_kernel,
        attester=_ATTESTER[tee],
        sev_guest=_SEV_GUEST[tee],
    )
    execute_local_command(
        ["chroot", mount_root, "/bin/bash", "-eux", "-c", chroot_script],
        logger=log,
        check=True,
    )
    tee_dir = paths.get_images_tee_dir(tee)
    log.info("Extracting kernel and initrd from guest")
    _extract_boot_file(
        mount_root, ("vmlinuz-*",), os.path.join(tee_dir, STEE_DIRECT_KERNEL)
    )
    _extract_boot_file(
        mount_root,
        (
            f"initrd.img-{target_kernel}",
            f"initramfs-{target_kernel}.img",
            "initrd.img-*",
            "initramfs-*.img",
        ),
        os.path.join(tee_dir, STEE_DIRECT_INITRD),
    )
    log.info("Baked guest into %s", paths.get_image_tee_path(tee))


def _build_measure_tool(tee: str) -> None:
    """Clone and build the TEE measurement tool into the images tee dir."""
    tee_dir = paths.get_images_tee_dir(tee)
    os.makedirs(tee_dir, exist_ok=True)
    repo, version = _MEASURE_REPO[tee]
    if tee == "snp":
        log.info("Cloning %s repository into %s", repo, tee_dir)
        execute_local_command(
            [
                "git",
                "clone",
                "--branch",
                version,
                "--single-branch",
                repo,
                os.path.join(tee_dir, "sev-snp-measure"),
            ],
            logger=log,
            check=True,
        )
    else:  # tdx
        tdx_dir = os.path.join(tee_dir, "tdx-measure")
        log.info("Cloning %s repository into %s", repo, tee_dir)
        execute_local_command(
            ["git", "clone", "--branch", version, "--single-branch", repo, tdx_dir],
            logger=log,
            check=True,
        )
        log.info("Patching tdx-measure to set initrd parameter correctly")
        kernel_file = os.path.join(tdx_dir, "src", "kernel.rs")
        text = Path(kernel_file).read_text(encoding="utf-8")
        old = 'let cmdline = kernel_cmdline.to_string() + " initrd=initrd";'
        new = 'let cmdline = "initrd=initrd ".to_string() + kernel_cmdline;'
        if old not in text:
            log.warning(
                "Expected initrd patch not found in %s; kernel.rs left unchanged",
                kernel_file,
            )
        Path(kernel_file).write_text(text.replace(old, new), encoding="utf-8")
        log.info("Building tdx-measure tool")
        execute_local_command(
            [
                "docker",
                "run",
                "--rm",
                "-v",
                f"{tee_dir}:/work",
                "-w",
                "/work",
                f"rust:{STEE_VERSION_RUST.removeprefix('v')}",
                "bash",
                "-lc",
                "cargo build --release --manifest-path /work/tdx-measure/cli/Cargo.toml",
            ],
            logger=log,
            check=True,
        )
        # The cargo build writes into the mounted volume, so the binary is not
        # lost when the --rm container exits; copy it next to the repo.
        built_binary = os.path.join(
            tee_dir, "tdx-measure", "cli", "target", "release", "tdx-measure"
        )
        if not os.path.isfile(built_binary):
            raise SimpliciTEEError(
                "tdx-measure build succeeded but the binary was not produced "
                f"at {built_binary}"
            )
        shutil.copy2(built_binary, os.path.join(tee_dir, "tdx-measure"))
        mok_dir = os.path.join(tdx_dir, "mok")
        os.makedirs(mok_dir, exist_ok=True)
        for name in (
            "acpi_tables.bin",
            "rsdp.bin",
            "table_loader.bin",
            "BootOrder.bin",
        ):
            Path(os.path.join(mok_dir, name)).touch()


def _extract_boot_file(mount_root: str, patterns: Sequence[str], output: str) -> None:
    boot_dir = os.path.join(mount_root, "boot")
    found = ""
    for pattern in patterns:
        matching = sorted(str(p) for p in Path(boot_dir).glob(pattern))
        if matching:
            found = matching[-1]
            break
    if not found:
        log.warning("Could not find boot file matching %s in %s", patterns, boot_dir)
        return
    log.info("Found boot file: %s", found)
    os.makedirs(os.path.dirname(output), exist_ok=True)
    shutil.copy2(found, output)
    os.chmod(output, 0o644)
    log.info("Extracted to %s", output)


def _gcc_toolchain() -> str:
    """Return the GCC version token used by the edk2 build system."""
    result = execute_local_command(["gcc", "-v"], check=False, capture_output=True)
    text = (result.stderr or result.stdout or b"").decode()
    version = ""
    for line in text.splitlines():
        if line.startswith("gcc version"):
            version = line.split()[-1].split("-")[0]
            break
    if not version:
        return "GCC5"
    major = version.split(".")[0]
    if major == "4":
        parts = version.split(".")
        minor = parts[1] if len(parts) > 1 else "0"
        return f"GCC{major}{minor}"
    return "GCC5"


def _validate_tee(tee: str) -> None:
    if tee not in STEE_SUPPORTED_TEE_TYPES:
        raise SimpliciTEEError(
            f"Unknown TEE: {tee}. "
            f"Available TEEs: {', '.join(STEE_SUPPORTED_TEE_TYPES)}"
        )


def _write_guest_conf(mount_root: str) -> None:
    guest_conf = os.path.join(mount_root, "opt", "guest-conf")
    os.makedirs(guest_conf, exist_ok=True)
    log.info("Copying attestation config files to guest")
    shutil.copy2(paths.get_aa_file(), os.path.join(guest_conf, "aa.toml"))
    shutil.copy2(paths.get_cdh_file(), os.path.join(guest_conf, "cdh.toml"))
    shutil.copy2(
        paths.get_unlock_disks_script(), os.path.join(guest_conf, "unlock_disks.sh")
    )


def bake(tee: str) -> None:
    """Bake the cloud image for the given TEE (installs guest components)."""
    _validate_tee(tee)
    require_tools("qemu-nbd", "fdisk", "blkid")

    target = paths.get_image_tee_path(tee)
    if os.path.isfile(target):
        overwrite = input(f"Output file {target} already exists. Overwrite? (y/N) ")
        if overwrite.strip().lower() != "y":
            log.info("Aborting.")
            return
        log.info("Removing existing output file %s", target)
        os.remove(target)
    log.info("Copying default image to %s", target)
    shutil.copy2(paths.get_image_path(), target)

    mount_paths: list[str] = []
    mount_root = ""
    try:
        devices.prepare_attach(_NBD_DEVICE, target, logger=log)
        partitions = devices.parse_fdisk_partitions(
            devices.run_fdisk(_NBD_DEVICE, logger=log), _NBD_DEVICE
        )
        log.info("Root partition: %s", partitions.root)
        if partitions.esp:
            log.info("EFI partition: %s", partitions.esp)

        mount_root = tempfile.mkdtemp(prefix="simplicitee-root-")
        _bake_guest(tee, partitions, mount_root, mount_paths)
    finally:
        if mount_root:
            devices.unmount_all(mount_paths, logger=log)
            try:
                os.rmdir(mount_root)
            except OSError:
                pass
        devices.detach_local(_NBD_DEVICE, logger=log)


def build_boot(tee: str) -> None:
    """Build the OVMF firmware and the measurement tool for the given TEE."""
    _validate_tee(tee)
    if tee == "tdx":
        require_tools("git", "make", "docker")
    else:
        require_tools("git", "make")

    temp_build = tempfile.mkdtemp(prefix="simplicitee-boot-")
    try:
        edk2_checkout = os.path.join(temp_build, "edk2")
        version = _EDK2_VERSION[tee]
        log.info("Cloning edk2 repository into %s", temp_build)
        execute_local_command(
            [
                "git",
                "clone",
                "--branch",
                version,
                "--single-branch",
                _GIT_OVMF_URL,
                edk2_checkout,
            ],
            logger=log,
            check=True,
        )
        gcc_toolchain = _gcc_toolchain()
        dsc, build_type, build_dir = _OVMF_OUTPUT[tee]
        log.info("Building edk2 OVMF.fd (%s)", dsc)
        log.warning(
            "The building need packages: uuid-dev python-is-python3 iasl nasm "
            "ninja-build python3-distutils libssl-dev"
        )
        execute_local_command(
            ["git", "submodule", "update", "--init", "--recursive"],
            cwd=edk2_checkout,
            logger=log,
            check=True,
        )
        execute_local_command(
            ["make", "-C", "BaseTools", "clean"],
            cwd=edk2_checkout,
            logger=log,
            check=True,
        )
        execute_local_command(
            ["make", "-C", "BaseTools", "-j", "2"],
            cwd=edk2_checkout,
            logger=log,
            check=True,
        )
        # edksetup.sh and build are shell-driven and need their shell env vars.
        build_command = (
            "export PYTHON_COMMAND=python3 && "
            ". ./edksetup.sh --reconfig >/dev/null 2>&1 && "
            f"nice build -q --cmd-len=64436 -n 2 -a X64 -t {gcc_toolchain} "
            f"-p {dsc} -b {build_type}"
        )
        execute_local_command(
            ["bash", "-lc", build_command],
            cwd=edk2_checkout,
            logger=log,
            check=True,
        )
        ovmf_src = os.path.join(
            edk2_checkout,
            "Build",
            build_dir,
            f"{build_type}_{gcc_toolchain}",
            "FV",
            "OVMF.fd",
        )
        if not os.path.isfile(ovmf_src):
            raise SimpliciTEEError(
                "edk2 build did not produce OVMF.fd at expected path "
                f"{ovmf_src}. Full build log is printed above."
            )
        dest = os.path.join(paths.get_images_tee_dir(tee), "OVMF.fd")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copy2(ovmf_src, dest)
        log.info("Copying OVMF file to %s", paths.get_images_tee_dir(tee))
        if tee != "nocc":
            _build_measure_tool(tee)
    finally:
        shutil.rmtree(temp_build, ignore_errors=True)


def clean(tee: str) -> None:
    """Remove previously built components for the given TEE."""
    _validate_tee(tee)
    tee_dir = paths.get_images_tee_dir(tee)
    log.info("Cleaning up previous built components in %s", tee_dir)
    if os.path.isdir(tee_dir):
        # Root-owned components raise PermissionError here; the CLI turns it into
        # a hint to re-run with sudo instead of silently leaving artifacts.
        shutil.rmtree(tee_dir)
        os.makedirs(tee_dir, exist_ok=True)
