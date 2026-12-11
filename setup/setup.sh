#!/bin/bash
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/common/base.sh"

init(){
    # if folder exists, print log and exit
    if [ -d "$STEE_HOME" ]; then
      log_info "simplicitee home directory already exists at $STEE_HOME"
      exit 0
    fi

    # create required directories
    log_info "Creating simplicitee directories at $STEE_HOME"
    mkdir -p "$STEE_HOME"     \
      "$STEE_ATTESTATION_DIR" \
      "$STEE_IMAGES_DIR"      \
      "$STEE_NOCC_DIR"        \
      "$STEE_SNP_DIR"         \
      "$STEE_SEV_DIR"         \
      "$STEE_ES_DIR"          \
      "$STEE_TDX_DIR"         \
      "$STEE_STEPS_DIR"
    log_info "SimpliciTEE setup completed"
}

uninstall(){
    need_root
    # if folder does not exist, print log and exit
    if [ ! -d "$STEE_HOME" ]; then
    log_info "simplicitee home directory does not exist at $STEE_HOME"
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
    log_info "Removing simplicitee home directory at $STEE_HOME"
    sudo rm -rf "$STEE_HOME"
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
  init "${2:-}"
fi
if [[ "${1:-}" == "uninstall" ]]; then  
  uninstall
fi