#!/bin/bash
set -euo pipefail

# Purpose: Unlock and mount all disks described by 'disk=' kernel cmdline args.
# Format per step: step=<name>
# Format per disk: disk=<mapper_name>:<mount_point>:<UUID>
# - UUID: LUKS container UUID when encrypted; filesystem UUID when plain.
# - mapper_name: name for the dm-crypt mapping (for LUKS) or arbitrary name (for plain).
# - mount_point: where to mount the unlocked/mapped disk.
# Keys for LUKS disks will be fetched via CDH at:
#   path = /run/confidential-containers/cdh/<mapper_name>.key
#   resource_uri = kbs:///<step>/keys/<mapper_name>.key

# ---------- settings ----------
AA_BIN="/usr/local/bin/attestation-agent"
CDH_BIN="/usr/local/bin/confidential-data-hub"

AA_CFG="/opt/guest-conf/aa.toml"
CDH_CFG="/opt/guest-conf/cdh.toml"

CDH_KEY_DIR="/run/confidential-containers/cdh"

# Path where the kernel cmdline is stored inside the VM
KERNEL_CMDLINE="/tmp/cmdline.txt"

LOG(){ printf '[%s] %s\n' "$(date -Iseconds)" "$*" >&2; }

# ---------- helpers ----------
get_cmd_arg() {
  # Usage: get_cmd_arg key ; returns value or empty
  local key="$1"
  awk -v RS=' ' -v FS='=' -v K="$key" '$1==K{print $2}' $KERNEL_CMDLINE 2>/dev/null || true
}

ensure_dirs() {
  mkdir -p "$(dirname "$CDH_CFG")" "$CDH_KEY_DIR"
  chmod 700 /run/confidential-containers || true
  chmod 755 "$CDH_KEY_DIR" || true
}

append_credential_to_cdh() {
  local path="$1" uri="$2"
  if [ ! -f "$CDH_CFG" ]; then
    LOG "Creating minimal $CDH_CFG"
    cat >"$CDH_CFG" <<'EOF'
# Minimal CDH config. If you already have one, this script will only append credentials.
# Add/adjust your KBS and AA endpoints in aa.toml/cdh.toml as needed.
EOF
  fi

  # Append a credential block for this key
  cat >>"$CDH_CFG" <<EOF

[[credentials]]
path = "$path"
resource_uri = "$uri"
EOF
  chmod 0644 "$CDH_CFG" || true
}

start_if_absent() {
  # $1 binary, $2 args..., logs to /run/*.log
  local bin="$1"; shift
  local name="$(basename "$bin")"
  if ! pgrep -x "$name" >/dev/null 2>&1; then
    LOG "Starting $name"
    "$bin" "$@" >/run/"$name".log 2>&1 &
    sleep 2
  else
    LOG "$name already running"
  fi
}

wait_for_key() {
  local p="$1" ; local timeout="${2:-120}"
  for _ in $(seq 1 "$timeout"); do
    if [ -s "$p" ]; then chmod 0400 "$p" || true; return 0; fi
    sleep 1
  done
  return 1
}

is_mounted() {
  local p="$1"
  mountpoint -q -- "$p" 2>/dev/null
}

resolve_device_by_uuid() {
  local uuid="$1"
  local path="/dev/disk/by-uuid/$uuid"
  if [ -e "$path" ]; then
    readlink -f -- "$path"
    return 0
  fi
  blkid -t UUID="$uuid" -o device 2>/dev/null || true
}

get_uuid_type() {
  # Returns the TYPE of a device with the given UUID (e.g., crypto_LUKS, ext4, xfs)
  local uuid="$1"
  local dev
  dev="$(resolve_device_by_uuid "$uuid")"
  if [ -z "$dev" ]; then
    echo ""; return 1
  fi
  blkid -s TYPE -o value "$dev" 2>/dev/null || true
}

root_device() {
  local root_token
  root_token="$(get_cmd_arg root || true)"
  if [ -z "$root_token" ]; then
    echo ""; return 0
  fi
  if [[ "$root_token" == UUID=* ]]; then
    local ruuid="${root_token#UUID=}"
    resolve_device_by_uuid "$ruuid"
  else
    readlink -f -- "$root_token" 2>/dev/null || echo "$root_token"
  fi
}

# ---------- main ----------
LOG "unlock_disks.sh starting"

ensure_dirs

# Parse step name
STEP_NAME="$(get_cmd_arg step || true)"
if [ -z "$STEP_NAME" ]; then
  LOG "ERROR: step=<name> not provided on kernel cmdline"
  exit 1
fi

# Collect disk entries from cmdline
mapfile -t DISK_TOKENS < <(tr ' ' '\n' < $KERNEL_CMDLINE | grep -E '^disk=')
if [ "${#DISK_TOKENS[@]}" -eq 0 ]; then
  LOG "FINISHED: No disk= entries found on cmdline; nothing to do"
  exit 0
fi

# Parse into structures
declare -a MAP_NAMES=()
declare -a MOUNT_POINTS=()
declare -a UUIDS=()
for tok in "${DISK_TOKENS[@]}"; do
  val="${tok#disk=}"
  mapper_name="${val%%:*}"
  rest="${val#*:}"
  mount_point="${rest%%:*}"
  uuid="${rest#*:}"

  if [ -z "$mapper_name" ] || [ -z "$mount_point" ] || [ -z "$uuid" ]; then
    LOG "WARNING: malformed disk entry '$tok' — skipping"
    continue
  fi

  MAP_NAMES+=("$mapper_name")
  MOUNT_POINTS+=("$mount_point")
  UUIDS+=("$uuid")
done

# Prepare CDH credentials for encrypted disks
need_kbs=false
for i in "$(seq 0 $((${#UUIDS[@]}-1)))"; do :; done 2>/dev/null || true

# Remove all existing credentials sections while keeping other content
if [ -f "$CDH_CFG" ]; then
  awk '
    /^\[\[credentials\]\]/ { in_cred=1; next }
    in_cred && /^$/ { in_cred=0; next }
    in_cred && /^(path|resource_uri) =/ { next }
    !in_cred { print }
  ' "$CDH_CFG" > "${CDH_CFG}.tmp"
  mv "${CDH_CFG}.tmp" "$CDH_CFG"
fi

# Append credentials for LUKS disks
for idx in $(seq 0 $((${#UUIDS[@]}-1))); do
  uuid="${UUIDS[$idx]}"
  mapper_name="${MAP_NAMES[$idx]}"
  
  # Determine if this is a LUKS disk by checking the UUID type
  uuid_type="$(get_uuid_type "$uuid" || true)"
  
  if [ "$uuid_type" = "crypto_LUKS" ]; then
    need_kbs=true
    key_path="$CDH_KEY_DIR/${mapper_name}.key"
    data_uri="kbs:///$STEP_NAME/keys/${mapper_name}.key"
    append_credential_to_cdh "$key_path" "$data_uri"
  fi
done

# Start AA and CDH only if we have encrypted disks
if $need_kbs; then
  if [ ! -x "$AA_BIN" ] || [ ! -x "$CDH_BIN" ]; then
    LOG "ERROR: attestation-agent or confidential-data-hub binary missing"
    exit 1
  fi
  start_if_absent "$AA_BIN" --config-file "$AA_CFG"
  start_if_absent "$CDH_BIN" -c "$CDH_CFG"
fi

# Resolve device paths and categorize disks
declare -A LUKS_DEV_BY_IDX=()
declare -a PLAIN_DISK_INDICES=()
for idx in $(seq 0 $((${#UUIDS[@]}-1))); do
  uuid="${UUIDS[$idx]}"
  uuid_type="$(get_uuid_type "$uuid" || true)"
  
  if [ "$uuid_type" = "crypto_LUKS" ]; then
    # LUKS disk
    dev="$(resolve_device_by_uuid "$uuid")"
    if [ -z "$dev" ]; then
      LOG "ERROR: Unable to resolve device for LUKS UUID $uuid"
      exit 1
    fi
    LUKS_DEV_BY_IDX[$idx]="$dev"
  elif [ -n "$uuid_type" ]; then
    # Plain disk with filesystem UUID
    PLAIN_DISK_INDICES+=("$idx")
  else
    LOG "ERROR: Cannot determine type for UUID $uuid (disk ${MAP_NAMES[$idx]})"
    exit 1
  fi
done

# Map and mount encrypted disks
for idx in $(seq 0 $((${#UUIDS[@]}-1))); do
  # Skip non-LUKS disks
  if [ -z "${LUKS_DEV_BY_IDX[$idx]:-}" ]; then continue; fi
  
  uuid="${UUIDS[$idx]}"
  mapper_name="${MAP_NAMES[$idx]}"
  mount_point="${MOUNT_POINTS[$idx]}"
  key_path="$CDH_KEY_DIR/${mapper_name}.key"
  dev="${LUKS_DEV_BY_IDX[$idx]}"

  LOG "Processing LUKS disk mapper=$mapper_name uuid=$uuid dev=$dev"
  LOG "Waiting for key $key_path"
  if ! wait_for_key "$key_path" 180; then
    LOG "ERROR: timed out waiting for key $key_path"
    exit 1
  fi

  if cryptsetup status "$mapper_name" >/dev/null 2>&1; then
    LOG "Mapper $mapper_name already open"
  else
    LOG "Opening LUKS $dev as $mapper_name"
    /sbin/cryptsetup open "$dev" "$mapper_name" --key-file "$key_path"
  fi

  mkdir -p "$mount_point"
  if is_mounted "$mount_point"; then
    LOG "Mountpoint $mount_point already mounted"
  else
    LOG "Mounting /dev/mapper/$mapper_name -> $mount_point"
    mount "/dev/mapper/$mapper_name" "$mount_point"
  fi
done

# Mount plain disks by their filesystem UUID
for idx in "${PLAIN_DISK_INDICES[@]}"; do
  uuid="${UUIDS[$idx]}"
  mapper_name="${MAP_NAMES[$idx]}"
  mount_point="${MOUNT_POINTS[$idx]}"
  
  dev="$(resolve_device_by_uuid "$uuid")"
  if [ -z "$dev" ]; then
    LOG "ERROR: Unable to resolve device for filesystem UUID $uuid (disk $mapper_name)"
    exit 1
  fi

  LOG "Processing plain disk name=$mapper_name uuid=$uuid dev=$dev"
  mkdir -p "$mount_point"
  if is_mounted "$mount_point"; then
    LOG "Mountpoint $mount_point already mounted"
  else
    LOG "Mounting $dev -> $mount_point"
    mount "$dev" "$mount_point"
  fi
done

LOG "FINISHED: All disks processed."