#!/bin/bash
set -euo pipefail

# Load common
source "$(dirname -- "${BASH_SOURCE[0]}")/common/base.sh"

TRUSTEE_VERSION="v0.14.0"
KBS_CLIENT="${KBS_CLIENT:-$SIMPLICITEE_TRUSTEE_DIR/target/release/kbs-client}"
AUTH_PRIVATE_KEY="${AUTH_PRIVATE_KEY:-$SIMPLICITEE_TRUSTEE_DIR/kbs/config/private.key}"
AUTH_PUBLIC_KEY="${AUTH_PUBLIC_KEY:-$SIMPLICITEE_TRUSTEE_DIR/kbs/config/public.pub}"
INITIAL_KBS_CONFIG_FILE="${INITIAL_KBS_CONFIG_FILE:-$SIMPLICITEE_TRUSTEE_DIR/kbs/config/docker-compose/kbs-config.toml}"

# Set to 1 to run trustee components in debug mode
DEBUG="${DEBUG:-1}" 

# Cleaning function
clean() {
  need docker compose
  cd "$SIMPLICITEE_TRUSTEE_DIR"
  log_info "Removing trustee components"
  docker compose down --rmi all
  log_info "Removing trustee build dir %s" "$SIMPLICITEE_TRUSTEE_DIR"
  sudo rm -rf "$SIMPLICITEE_TRUSTEE_DIR"
}

start(){
  need docker compose
  cd "$SIMPLICITEE_TRUSTEE_DIR"
  if docker compose ps --status=running --services --quiet | grep -q .; then
    log_info "trustee services are already running. If you want to re-start them run 'make stop_attestation' first"
    exit 0
  fi

  # Start trustee services
  if [ "$DEBUG" -ne 0 ]; then
    log_info "Starting trustee components in debug mode"
    echo "RUST_LOG=debug" > debug.env
    docker compose --env-file debug.env up -d
  else
    log_info "Starting trustee components in non-debug mode"
    docker compose up -d
  fi
  log_info "trustee components started"
}

stop(){
  need docker compose
  cd "$SIMPLICITEE_TRUSTEE_DIR"
  log_info "Stopping trustee components"
  docker compose stop
  log_info "trustee components stopped"
}

status(){
  need docker compose
  cd "$SIMPLICITEE_TRUSTEE_DIR"
  docker compose ps
}

build(){
  need_root
  need openssl
  need docker compose
  # Clone trustee repo if not already present
  if [ ! -d "$SIMPLICITEE_TRUSTEE_DIR" ]; then
    git clone --branch "$TRUSTEE_VERSION" --single-branch https://github.com/confidential-containers/trustee.git "$SIMPLICITEE_TRUSTEE_DIR"
    # Replacing admin key (used later to update resources and policies)
    log_info "Generating new admin keypair"
    sudo openssl genpkey -algorithm ed25519 -out ${AUTH_PRIVATE_KEY}
    sudo openssl pkey -in ${AUTH_PRIVATE_KEY} -pubout -out ${AUTH_PUBLIC_KEY}
    # Replacing kbs config file
    log_info "Replacing kbs config file at %s" "$INITIAL_KBS_CONFIG_FILE"
    rm -f "$INITIAL_KBS_CONFIG_FILE"
    cp "$SIMPLICITEE_KBS_CONFIG_FILE" "$INITIAL_KBS_CONFIG_FILE"
  else
    log_info "trustee repository already exists at %s, if you want to re-build it run 'make clean_attestation'" "$SIMPLICITEE_TRUSTEE_DIR"
    exit 0
  fi

  # Pulling KBS, AS and RVPS via docker-compose
  log_info "Pulling trustee components"
  cd "$SIMPLICITEE_TRUSTEE_DIR"
  docker compose pull

  # Building kbs-client
  log_info "Installing useful packages for building kbs-client"
  sudo apt-get install -y build-essential pkg-config libtss2-dev
  need cargo
  log_info "Building kbs-client in %s" "$KBS_CLIENT"
  cargo build -p kbs-client --release

  # Check that kbs-client was built
  if [[ -x "$KBS_CLIENT" ]]; then
    log_info "Built kbs-client at %s" "$KBS_CLIENT"
  else
    log_error "Build finished but %s is still missing or not executable" "$KBS_CLIENT"
    exit 1
  fi
}

case "${1:-}" in
  start|stop|status|clean|build) ;;
  *)
    echo "Usage: $0 {start|stop|status|clean|build}"
    echo "  start - Start trustee components (KBS, AS and RVPS)"
    echo "  stop - Stop trustee components (KBS, AS and RVPS)"
    echo "  status - Show status of trustee components (KBS, AS and RVPS)"
    echo "  clean - Stop and remove trustee components and clean up build and target directories"
    echo "  build - Build trustee components (KBS, AS and RVPS)"
    exit 1
    ;;
esac
if [[ "${1:-}" == "start" ]]; then
  start
fi
if [[ "${1:-}" == "stop" ]]; then
  stop
fi
if [[ "${1:-}" == "status" ]]; then
  status
fi
if [[ "${1:-}" == "clean" ]]; then
  clean
fi
if [[ "${1:-}" == "build" ]]; then
  build
fi