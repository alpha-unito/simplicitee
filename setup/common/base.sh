# Guard against double-loading
[[ ${COMMON_SH:-} ]] && return 0; COMMON_SH=1

# Strict mode (adjust to taste)
set -euo pipefail
IFS=$'\n\t'

# Resolve this file's dir, even through symlinks
_common_source=${BASH_SOURCE[0]}
while [ -h "$_common_source" ]; do
  _dir=$(cd -P -- "$(dirname -- "$_common_source")" && pwd)
  _common_source=$(readlink "$_common_source")
  [[ $_common_source != /* ]] && _common_source="$_dir/$_common_source"
done
COMMON_DIR=$(cd -P -- "$(dirname -- "$_common_source")" && pwd)
REPO_ROOT=$(cd -- "$COMMON_DIR/.." && pwd)
BASE_CONFIG_DIR="$REPO_ROOT/config"
BASE_AA_TEMPLATE="$BASE_CONFIG_DIR/aa_template.toml"
BASE_CDH_TEMPLATE="$BASE_CONFIG_DIR/cdh_template.toml"
BASE_KBS_CONFIG_FILE="$BASE_CONFIG_DIR/kbs_config.toml"
BASE_COMPOSE_TEMPLATE="$BASE_CONFIG_DIR/docker_compose_template.yml"
BASE_UNLOCK_DISKS_SCRIPT="$BASE_CONFIG_DIR/unlock_disks.sh"
BASE_RESOURCE_POLICY_FILE="$BASE_CONFIG_DIR/resource_policy.rego"
BASE_ATTESTATION_POLICY_FILE="$BASE_CONFIG_DIR/attestation_policy.rego"
BASE_TDX_REPLAY_RUST_FILE="$BASE_CONFIG_DIR/tdx_replay.rs"
BASE_KBS_PATCH_FILE="$BASE_CONFIG_DIR/kbs.patch"
BASE_IMAGE_DIR="$REPO_ROOT/image"
BASE_TEE_DIR="$BASE_IMAGE_DIR/tee"

# Load logger and vars
source "$REPO_ROOT/common/logger.sh"
source "$REPO_ROOT/common/vars.sh"

# Useful helpers
die() { log_error '%s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null || { log_error "Missing tool: $1"; exit 1; }; }
need_root() { 
  # Asks sudo once at the beginning
  if [[ $EUID -ne 0 ]]; then
    # If sudo works without prompting, great; otherwise fall back to interactive -v.
    if ! sudo -n true 2>/dev/null; then
      log_info "Requesting sudo permissions"
      sudo -v || { log_error "sudo permissions are required"; exit 1; }
    fi
  fi 
}