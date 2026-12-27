"""Initialize and uninstall the local SimpliciTEE environment."""

from __future__ import annotations

import logging
import os
import subprocess
from shutil import rmtree

from simplicitee import STEE_SUPPORTED_TEE_TYPES
from simplicitee.commands.setup import attestation
from simplicitee.utils import get_logger, paths
from simplicitee.utils.exception import SimpliciTEEError

log = get_logger("simplicitee", level=logging.INFO)


def init() -> None:
    """Create the SimpliciTEE home directory tree if it does not already exist."""
    home = paths.get_home()
    if os.path.isdir(home):
        log.info("SimpliciTEE home directory already exists at %s", home)
        return

    log.info("Creating SimpliciTEE directories at %s", home)
    for directory in [
        home,
        paths.get_attestation_dir(),
        paths.get_images_base_dir(),
        *(paths.get_images_folder(tee) for tee in STEE_SUPPORTED_TEE_TYPES),
        paths.get_steps_folder(),
    ]:
        os.makedirs(directory, exist_ok=True)
    log.info("SimpliciTEE setup completed")


def uninstall() -> None:
    """Uninstall SimpliciTEE: clean attestation components and remove home."""
    home = paths.get_home()
    if not os.path.isdir(home):
        log.info("SimpliciTEE home directory does not exist at %s", home)
        return

    confirmation = input(
        "Are you sure you want to uninstall SimpliciTEE? This will remove all "
        "configurations and images. (y/n): "
    )
    if confirmation.strip().lower() != "y":
        log.info("Uninstallation cancelled")
        return

    try:
        attestation.clean()
    except (
        SimpliciTEEError,
        subprocess.CalledProcessError,
        PermissionError,
        OSError,
    ) as e:
        log.warning("Could not clean attestation components: %s", e)

    log.info("Removing SimpliciTEE home directory at %s", home)
    rmtree(home)
    log.info("SimpliciTEE uninstallation completed")
