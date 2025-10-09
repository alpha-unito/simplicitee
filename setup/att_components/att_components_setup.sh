#!/bin/bash
set -euo pipefail

# Load common
source "$(dirname -- "${BASH_SOURCE[0]}")/../common/base.sh"
need_root

BUILD_DIR="${BUILD_DIR:-$(pwd)/build}"
TARGET_DIR="${TARGET_DIR:-$(pwd)/target}"
TRUSTEE_DIR="${TRUSTEE_DIR:-$BUILD_DIR/trustee}"
TRUSTEE_VERSION="v0.14.0"
# KBS_CONFIG_FILE="${KBS_CONFIG_FILE:-$TRUSTEE_DIR/kbs/config/docker-compose/kbs-config.toml}"
KBS_CLIENT="${KBS_CLIENT:-$TRUSTEE_DIR/target/release/kbs-client}"
AUTH_PRIVATE_KEY="${AUTH_PRIVATE_KEY:-$TRUSTEE_DIR/kbs/config/private.key}"
AUTH_PUBLIC_KEY="${AUTH_PUBLIC_KEY:-$TRUSTEE_DIR/kbs/config/public.pub}"
# Set to 1 to run trustee components in debug mode
DEBUG="${DEBUG:-1}" 

# Cleaning function
cleanup() {
  cd "$TRUSTEE_DIR"
  log_info "Removing trustee components (KBS, AS and RVPS)"
  docker compose down --rmi all
  log_info "Removing trustee build dir %s" "$BUILD_DIR"
  sudo rm -rf "$BUILD_DIR"
  log_info "Removing trustee target dir %s" "$TARGET_DIR"
  sudo rm -rf "$TARGET_DIR"
  exit 0
}

start(){
  log_info "Starting trustee components (KBS, AS and RVPS)"
  cd "$TRUSTEE_DIR"
  docker compose up -d
  exit 0
}

# If $1 is "clean", run cleanup and exit
if [[ "${1:-}" == "clean" ]]; then
  cleanup
fi

need openssl
need docker compose

# Clone trustee repo if not already present
mkdir -p "$BUILD_DIR"
if [ ! -d "$TRUSTEE_DIR" ]; then
  git clone --branch "$TRUSTEE_VERSION" --single-branch https://github.com/confidential-containers/trustee.git "$TRUSTEE_DIR"
  # Replacing admin key (used later to update resources and policies)
  log_info "Generating new admin keypair"
  sudo openssl genpkey -algorithm ed25519 -out ${AUTH_PRIVATE_KEY}
  sudo openssl pkey -in ${AUTH_PRIVATE_KEY} -pubout -out ${AUTH_PUBLIC_KEY}
fi

# Start KBS, AS and RVPS via docker-compose
cd "$TRUSTEE_DIR"
if [ "$DEBUG" -ne 0 ]; then
  log_info "Starting trustee components (KBS, AS and RVPS) in debug mode"
  echo "RUST_LOG=debug" > debug.env
  docker compose --env-file debug.env up -d
else
  log_info "Starting trustee components (KBS, AS and RVPS)"
  docker compose up -d
fi

# Check services are up
docker compose ps > /dev/null 2>&1
if [ $? -ne 0 ]; then
  log_error "Failed to start trustee components"
  exit 1
fi
log_info "Trustee services (KBS, AS and RVPS) are up."

# Build kbs-client if not already present
if [[ -x "$KBS_CLIENT" ]]; then
  log_info "Using existing kbs-client at %s" "$KBS_CLIENT"
else
  log_info "kbs-client not found/executable at %s — building it" "$KBS_CLIENT"
  log_info "Installing useful packages for building kbs-client"
  sudo apt-get install -y build-essential pkg-config libtss2-dev

  if ! command -v cargo >/dev/null; then
    log_error "cargo not found in PATH"; exit 127
  fi
  
  cargo build -p kbs-client --release

  # Re-check after build
  if [[ -x "$KBS_CLIENT" ]]; then
    log_info "Built kbs-client at %s" "$KBS_CLIENT"
  else
    log_error "Build finished but %s is still missing or not executable" "$KBS_CLIENT"
    exit 1
  fi
fi

# Check tool and admin key
need $KBS_CLIENT
[[ -f "$AUTH_PRIVATE_KEY" ]] || { log_error "!! Admin key not found: $AUTH_PRIVATE_KEY"; exit 1; }

# Copying tool and key to target dir
log_info "Copying kbs-client and admin private key to %s" "$TARGET_DIR"
mkdir -p "$TARGET_DIR"
sudo mkdir -p "$SYSTEM_TARGET_DIR"
cp "$KBS_CLIENT" "$TARGET_DIR"
sudo cp "$AUTH_PRIVATE_KEY" "$TARGET_DIR/private.key"
sudo cp "$KBS_CLIENT" "$SYSTEM_TARGET_DIR"
sudo cp "$AUTH_PRIVATE_KEY" "$SYSTEM_TARGET_DIR/private.key"