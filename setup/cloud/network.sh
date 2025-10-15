#!/bin/bash
set -euo pipefail

# Use the system libvirt by default; override with VIRSH env if needed.
VIRSH="${VIRSH:-virsh --connect qemu:///system}"

usage() {
  echo "Usage: $0 /path/to/network.xml"
  exit 1
}

[[ $# -eq 1 ]] || usage
XML_IN="$1"
[[ -f "$XML_IN" ]] || { echo "ERROR: File not found: $XML_IN" >&2; exit 2; }

# Ensure libvirtd is up (ignore if system doesn't use systemd or service is already running)
if command -v systemctl >/dev/null 2>&1; then
  sudo systemctl start libvirtd || true
fi

# Make a temp copy and sanitize:
#  - remove XML comments (so we can accept inline comments like your '# …' in the example)
#  - remove any <uuid>…</uuid> (libvirt will assign one)
#  - normalize whitespace a bit
TMP_XML="$(mktemp -t libvirt-net-XXXXXX.xml)"
trap 'rm -f "$TMP_XML"' EXIT

# Strip XML comments: <!-- ... -->
# Strip <uuid>...</uuid> lines
# Also strip inline shell-style comments that might be in the sample (# ...), if present.
awk '
  BEGIN { in_comment=0 }
  {
    line=$0
    # Remove shell-style comments starting with # (outside XML), if any
    sub(/#.*/,"",line)

    # Handle XML comments
    if (match(line, "<!--")) { in_comment=1 }
    if (!in_comment) print line
    if (match(line, "-->")) { in_comment=0 }
  }
' "$XML_IN" \
| sed -E 's@<uuid>[^<]+</uuid>@@g' \
| awk 'NF>0' > "$TMP_XML"

# Extract the network name from the sanitized XML
NET_NAME="$(sed -n 's@.*<name>\(.*\)</name>.*@\1@p' "$TMP_XML" | head -n1)"
if [[ -z "$NET_NAME" ]]; then
  echo "ERROR: Could not determine <name> from XML." >&2
  exit 3
fi

echo "-> Network name: $NET_NAME"

# If a network with this name exists, destroy and undefine it.
if $VIRSH net-info "$NET_NAME" >/dev/null 2>&1; then
  STATE="$($VIRSH net-info "$NET_NAME" | awk -F': *' '/Active/ {print $2}')"
  if [[ "$STATE" == "yes" ]]; then
    echo "-> Destroying active network: $NET_NAME"
    sudo $VIRSH net-destroy "$NET_NAME"
  fi
  echo "-> Undefining network: $NET_NAME"
  sudo $VIRSH net-undefine "$NET_NAME"
fi

# Define new network from sanitized XML
echo "-> Defining network from XML…"
sudo $VIRSH net-define "$TMP_XML"

# Autostart + start
echo "-> Enabling autostart…"
sudo $VIRSH net-autostart "$NET_NAME"

echo "-> Starting network…"
sudo $VIRSH net-start "$NET_NAME"

echo "-> Done."
sudo $VIRSH net-dumpxml "$NET_NAME"
