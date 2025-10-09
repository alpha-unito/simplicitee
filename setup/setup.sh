#!/bin/bash
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/common/base.sh"

init(){
    # if folder exists, print log and exit
    if [ -d "$SIMPLICITEE_HOME_DIR" ]; then
    log_info "simplicitee home directory already exists at $SIMPLICITEE_HOME_DIR"
    exit 0
    fi

    # create required directories
    log_info "Creating simplicitee directories at $SIMPLICITEE_HOME_DIR"
    mkdir -p "$SIMPLICITEE_HOME_DIR"
    mkdir -p "$SIMPLICITEE_ATTESTATION_DIR"
    mkdir -p "$SIMPLICITEE_IMAGES_DIR"
    mkdir -p "$SIMPLICITEE_NOCC_DIR"
    mkdir -p "$SIMPLICITEE_SNP_DIR"
    mkdir -p "$SIMPLICITEE_SEV_DIR"
    mkdir -p "$SIMPLICITEE_ES_DIR"
    mkdir -p "$SIMPLICITEE_TDX_DIR"
    mkdir -p "$SIMPLICITEE_STEPS_DIR"

    # copy configuration files
    log_info "Copying configuration files to $SIMPLICITEE_HOME_DIR"
    cp "$CONFIG_DIR"* "$SIMPLICITEE_ATTESTATION_DIR"
    log_info "SimpliciTEE setup completed"
}

uninstall(){
    need_root
    # if folder does not exist, print log and exit
    if [ ! -d "$SIMPLICITEE_HOME_DIR" ]; then
    log_info "simplicitee home directory does not exist at $SIMPLICITEE_HOME_DIR"
    exit 0
    fi

    # before remove asks for confirmation
    read -p "Are you sure you want to uninstall SimpliciTEE? This will remove all configurations and images. (y/n): " confirm
    if [[ "$confirm" != "y" ]]; then
        log_info "Uninstallation cancelled"
        exit 0
    fi

    ./attestation.sh clean || true

    # remove simplicitee home directory
    log_info "Removing simplicitee home directory at $SIMPLICITEE_HOME_DIR"
    sudo rm -rf "$SIMPLICITEE_HOME_DIR"
    log_info "SimpliciTEE uninstallation completed"
}

# Main script
case "${1:-}" in
  init|uninstall) ;;
  *)
    echo "Usage: $0 {init|uninstall}"
    echo "  init - Initialize SimpliciTEE environment"
    echo "  uninstall - Uninstall SimpliciTEE and remove all configurations and images"
    exit 1
    ;;
esac
if [[ "${1:-}" == "init" ]]; then
  init
fi
if [[ "${1:-}" == "uninstall" ]]; then  
  uninstall
fi