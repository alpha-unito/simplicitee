import os

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
PROJECT_UTILS = os.path.join(PROJECT_ROOT, "utils")
PROJECT_CLOUD_INIT_TEMPLATE = os.path.join(PROJECT_UTILS, "cloud_init_template")

# Define the local configuration folder path and the image folder name
SIMPLICITEE_FOLDER_NAME = ".simplicitee"
SIMPLICITEE_FOLDER = os.path.expanduser("~/" + SIMPLICITEE_FOLDER_NAME)
SIMPLICITEE_STEPS_FOLDER_NAME = "steps"
SIMPLICITEE_STEPS_FOLDER = os.path.join(SIMPLICITEE_FOLDER, SIMPLICITEE_STEPS_FOLDER_NAME)
SIMPLICITEE_STEP_CONF_FILENAME = "conf.toml"

SIMPLICITEE_IMAGES_FOLDER = os.path.join(SIMPLICITEE_FOLDER, "images")
SIMPLICITEE_IMAGE_NAME = "image.qcow2"
SIMPLICITEE_OVMF_NAME = "OVMF.fd"
SIMPLICITEE_ENC_IMAGE_NAME = "enc.qcow2"
SIMPLICITEE_DIRECT_KERNEL = "vmlinuz"
SIMPLICITEE_DIRECT_INITRD = "initramfs.cpio"
SIMPLICITEE_ROOT_LUKS_KEY = "luks-root.key"
SIMPLICITEE_ROOT_LUKS_KEY_PATH = os.path.join("/run/confidential-containers/cdh/", SIMPLICITEE_ROOT_LUKS_KEY)

SIMPLICITEE_NOCC_FOLDER = os.path.join(SIMPLICITEE_IMAGES_FOLDER, "nocc")
SIMPLICITEE_SNP_FOLDER = os.path.join(SIMPLICITEE_IMAGES_FOLDER, "snp")
SIMPLICITEE_TDX_FOLDER = os.path.join(SIMPLICITEE_IMAGES_FOLDER, "tdx")

SIMPLICITEE_ATTESTATION_FOLDER_NAME = "attestation"
SIMPLICITEE_ATTESTATION_FOLDER = os.path.join(SIMPLICITEE_FOLDER, SIMPLICITEE_ATTESTATION_FOLDER_NAME)
SIMPLICITEE_TRUSTEE_FOLDER_NAME = "trustee"
SIMPLICITEE_TRUSTEE_FOLDER = os.path.join(SIMPLICITEE_ATTESTATION_FOLDER, SIMPLICITEE_TRUSTEE_FOLDER_NAME)
SIMPLICITEE_KBS_CLIENT = os.path.join(SIMPLICITEE_TRUSTEE_FOLDER, "target", "release", "kbs-client")
SIMPLICITEE_AUTH_PRIVATE_KEY = os.path.join(SIMPLICITEE_TRUSTEE_FOLDER, "kbs", "config", "private.key")
SIMPLICITEE_AUTH_PUBLIC_KEY = os.path.join(SIMPLICITEE_TRUSTEE_FOLDER, "kbs", "config", "public.key")

IMAGE_FOLDER = "image/"

# # Define the remote configuration folder path and configuration file name
# CPS_STEE_FOLDER = "/etc/stee/"
# CSP_CONFIGURATION_FILE_NAME = "available_configuration.toml"

# # Define the curated catolog access information
# CURATED_IMAGES_CONFIG_FILE = os.path.expanduser("~/.ssh/config")
# CURATED_IMAGES_HOST_ALIAS = "santis-2.maas"
# CURATED_IMAGES_FOLDER = "/etc/stee/catalog_images/"