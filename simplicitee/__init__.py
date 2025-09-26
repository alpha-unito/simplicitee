import os

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

# Define the local configuration folder path and the image folder name
CONF_FOLDER = os.path.expanduser("~/.stee/")
CONF_FILE_NAME = "conf.toml"
IMAGE_FOLDER = "image/"

# Define the remote configuration folder path and configuration file name
CPS_STEE_FOLDER = "/etc/stee/"
CSP_CONFIGURATION_FILE_NAME = "available_configuration.toml"

# Define the curated catolog access information
CURATED_IMAGES_CONFIG_FILE = os.path.expanduser("~/.ssh/config")
CURATED_IMAGES_HOST_ALIAS = "santis-2.maas"
CURATED_IMAGES_FOLDER = "/etc/stee/catalog_images/"