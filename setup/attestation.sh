#!/bin/bash
set -euo pipefail

# Load common
source "$(dirname -- "${BASH_SOURCE[0]}")/common/base.sh"

TRUSTEE_VERSION="v0.14.0"
CA_KEY="${CA_KEY:-$SIMPLICITEE_ATTESTATION_DIR/ca.key}"
CA_CERT="${CA_CERT:-$SIMPLICITEE_ATTESTATION_DIR/ca.crt}"
KBS_SERVER_KEY="${KBS_SERVER_KEY:-$SIMPLICITEE_ATTESTATION_DIR/kbs_server.key}"
KBS_CSR="${KBS_CSR:-$SIMPLICITEE_ATTESTATION_DIR/kbs_server.csr}"
KBS_SERVER_CERT="${KBS_SERVER_CERT:-$SIMPLICITEE_ATTESTATION_DIR/kbs_server.crt}"
KBS_CLIENT="${KBS_CLIENT:-$SIMPLICITEE_TRUSTEE_DIR/target/release/kbs-client}"
AUTH_PRIVATE_KEY="${AUTH_PRIVATE_KEY:-$SIMPLICITEE_TRUSTEE_DIR/kbs/config/private.key}"
AUTH_PUBLIC_KEY="${AUTH_PUBLIC_KEY:-$SIMPLICITEE_TRUSTEE_DIR/kbs/config/public.pub}"
INITIAL_KBS_CONFIG_FILE="${INITIAL_KBS_CONFIG_FILE:-$SIMPLICITEE_TRUSTEE_DIR/kbs/config/docker-compose/kbs-config.toml}"

# Set to 1 to run trustee components in debug mode
DEBUG="${DEBUG:-1}" 

# Cleaning function
clean() {
  if [ -d "$SIMPLICITEE_TRUSTEE_DIR" ]; then
    need docker compose
    cd "$SIMPLICITEE_TRUSTEE_DIR"
    log_info "Removing trustee components"
    docker compose down --rmi all
    log_info "Removing trustee build dir %s" "$SIMPLICITEE_TRUSTEE_DIR"
    sudo rm -rf "$SIMPLICITEE_TRUSTEE_DIR"
  fi
  sudo rm -f "$SIMPLICITEE_ATTESTATION_DIR"/*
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
  log_info "Setting default attestation policy in KBS"
  $KBS_CLIENT --cert-file $CA_CERT --url "https://127.0.0.1:4433" config --auth-private-key $AUTH_PRIVATE_KEY set-attestation-policy --policy-file  $SIMPLICITEE_ATTESTATION_POLICY_FILE --id default_cpu
  $KBS_CLIENT --cert-file $CA_CERT --url "https://127.0.0.1:4433" config --auth-private-key $AUTH_PRIVATE_KEY set-attestation-policy --policy-file  $SIMPLICITEE_ATTESTATION_POLICY_FILE --id default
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

  # in $1 we expect the IP of the host where attestation services will run
  if [ -z "${1:-}" ]; then
    log_error "No host IP provided for attestation services. Usage: $0 init <host-ip>"
    exit 1
  fi
  HOST_IP="$1"

  # copy configuration files
  log_info "Copying configuration files to $SIMPLICITEE_ATTESTATION_DIR"
  cp "$BASE_UNLOCK_DISKS_SCRIPT" "$SIMPLICITEE_UNLOCK_DISKS_SCRIPT"
  sed -e "s/AS_IP/${HOST_IP}/g" \
  -e "s/AS_PORT/${SIMPLICITEE_AS_PORT}/g" \
  -e "s/KBS_IP/${HOST_IP}/g" \
  -e "s/KBS_PORT/${SIMPLICITEE_KBS_PORT}/g" \
  "$BASE_AA_TEMPLATE" > "$SIMPLICITEE_AA_FILE"

  sed -e "s|KBS_IP|$HOST_IP|g" \
  -e "s|KBS_PORT|$SIMPLICITEE_KBS_PORT|g" \
  "$BASE_CDH_TEMPLATE" > "$SIMPLICITEE_CDH_FILE"
  
  log_info "Copying $BASE_KBS_CONFIG_FILE to kbs_config.toml to $SIMPLICITEE_KBS_CONFIG_FILE"
  cp "$BASE_KBS_CONFIG_FILE" "$SIMPLICITEE_KBS_CONFIG_FILE"

  log_info "Copying $BASE_RESOURCE_POLICY_FILE to $SIMPLICITEE_RESOURCE_POLICY_FILE"
  cp "$BASE_RESOURCE_POLICY_FILE" "$SIMPLICITEE_RESOURCE_POLICY_FILE"

  log_info "Copying $BASE_ATTESTATION_POLICY_FILE to $SIMPLICITEE_ATTESTATION_POLICY_FILE"
  cp "$BASE_ATTESTATION_POLICY_FILE" "$SIMPLICITEE_ATTESTATION_POLICY_FILE"

  # Clone trustee repo if not already present
  if [ ! -d "$SIMPLICITEE_TRUSTEE_DIR" ]; then
    git clone --branch "$TRUSTEE_VERSION" --single-branch https://github.com/confidential-containers/trustee.git "$SIMPLICITEE_TRUSTEE_DIR"

    # Applying patches to trustee codebase
    log_info "Applying patches to trustee codebase"
    cd "$SIMPLICITEE_TRUSTEE_DIR"
    git apply "$BASE_KBS_PATCH_FILE"

    # Replacing admin key (used later to update resources and policies)
    log_info "Generating new admin keypair"
    sudo openssl genpkey -algorithm ed25519 -out ${AUTH_PRIVATE_KEY}
    sudo openssl pkey -in ${AUTH_PRIVATE_KEY} -pubout -out ${AUTH_PUBLIC_KEY}
    # Replacing kbs config file
    log_info "Replacing kbs config file at %s" "$INITIAL_KBS_CONFIG_FILE"
    rm -f "$INITIAL_KBS_CONFIG_FILE"
    cp "$SIMPLICITEE_KBS_CONFIG_FILE" "$INITIAL_KBS_CONFIG_FILE"

  # Generating local CA and KBS server certificates
  log_info "Generating local root CA key for KBS"
    openssl genrsa -out "${CA_KEY}" 4096
    log_info "Generating local root CA certificate for KBS"
    openssl req -x509 -new -nodes -key "${CA_KEY}" -sha256 -days 3650 -subj "/CN=Local KBS Dev CA" -out "${CA_CERT}"
    log_info "Generating KBS server key"
    openssl genrsa -out "${KBS_SERVER_KEY}" 2048
  # Create OpenSSL extension file to include SANs for HOST_IP and 127.0.0.1
  KBS_EXT_FILE="${SIMPLICITEE_ATTESTATION_DIR}/kbs_server_ext.cnf"
  log_info "Writing OpenSSL SAN config to %s (HOST_IP=%s)" "$KBS_EXT_FILE" "$HOST_IP"
  cat > "$KBS_EXT_FILE" <<EOF
[ req ]
distinguished_name = req_distinguished_name
req_extensions = v3_req
prompt = no

[ req_distinguished_name ]
CN = KBS Server

[ v3_req ]
basicConstraints = CA:FALSE
keyUsage = digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = @alt_names

[ alt_names ]
IP.1 = 127.0.0.1
IP.2 = ${HOST_IP}
DNS.1 = localhost
EOF

  log_info "Generating KBS server CSR with SANs (127.0.0.1 and %s)" "$HOST_IP"
  openssl req -new -key "${KBS_SERVER_KEY}" -out "${KBS_CSR}" -config "$KBS_EXT_FILE"
  log_info "Signing KBS server certificate with local CA (including SANs)"
  openssl x509 -req -in "${KBS_CSR}" -CA "${CA_CERT}" -CAkey "${CA_KEY}" -CAcreateserial -out "${KBS_SERVER_CERT}" -days 3650 -sha256 -extensions v3_req -extfile "$KBS_EXT_FILE"

    # Update docker-compose to use HTTPS for KBS
    log_info "Replacing the Docker Compose template to enable HTTPS for KBS"
    cp "$BASE_COMPOSE_TEMPLATE" "$SIMPLICITEE_TRUSTEE_DIR/docker-compose.yml"
    log_info "Replacing paths in volumes for kbs server key and certificate in docker-compose.yml"
    sed -i "s|LOCAL_KBS_SERVER_KEY_PATH|${KBS_SERVER_KEY}|g" "$SIMPLICITEE_TRUSTEE_DIR/docker-compose.yml"
    sed -i "s|LOCAL_KBS_SERVER_CERT_PATH|${KBS_SERVER_CERT}|g" "$SIMPLICITEE_TRUSTEE_DIR/docker-compose.yml"

  # Update aa.toml and cdh.toml to include the CA certificate (trusted root)
  # Clients validate the KBS server cert against this root; using CA avoids pinning the leaf cert.
  log_info "Updating Attestation Agent and Confidential Data Hub configuration files to include KBS CA certificate"
  BODY=$(awk '/-----BEGIN CERTIFICATE-----/{f=1;next}/-----END CERTIFICATE-----/{f=0}f' "${CA_CERT}" | tr -d '\n')
    awk -v b="$BODY" '{gsub(/KBS_CERTIFICATE_STRING/, b)}1' "$SIMPLICITEE_AA_FILE" > "$SIMPLICITEE_AA_FILE.tmp" && mv "$SIMPLICITEE_AA_FILE.tmp" "$SIMPLICITEE_AA_FILE"
    awk -v b="$BODY" '{gsub(/KBS_CERTIFICATE_STRING/, b)}1' "$SIMPLICITEE_CDH_FILE" > "$SIMPLICITEE_CDH_FILE.tmp" && mv "$SIMPLICITEE_CDH_FILE.tmp" "$SIMPLICITEE_CDH_FILE"
  else
    log_info "trustee repository already exists at %s, if you want to re-build it run 'make clean_attestation'" "$SIMPLICITEE_TRUSTEE_DIR"
    exit 0
  fi

  # Pulling KBS, AS and RVPS via docker-compose
  log_info "Pulling trustee components"
  docker compose build kbs
  docker compose up -d

  # Building kbs-client
  log_warn "If you have not done so, install useful packages for building kbs-client: build-essential pkg-config libtss2-dev"
  need cargo
  log_info "Building kbs-client in %s" "$KBS_CLIENT"
  cargo build -p kbs-client --release

  # Check that kbs-client was built
  if [[ -x "$KBS_CLIENT" ]]; then
    log_info "Built kbs-client at %s" "$KBS_CLIENT"
    sudo chown root:root "$KBS_CLIENT"
    sudo chmod 4755 "$KBS_CLIENT"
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
    echo "  clean - Stop and remove trustee components (KBS, AS and RVPS)"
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
  build "${2:-}"
fi