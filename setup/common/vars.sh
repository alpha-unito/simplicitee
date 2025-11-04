# /home/USER/.simplicitee
# ├── attestation
# │   ├── aa.toml
# │   ├── cdh.toml
# │   ├── kbs_config.toml
# │   └── unlock_disks.sh
# │   ├── trustee
#           updated:
#           - kbs/config/private.key 
#           - kbs/config/public.key 
#           - kbs/config/docker-compose/kbs-config.toml
#           - target/release/kbs-client
# ├── images
# │   ├── image.qcow2
# │   ├── nocc
# │   │   └── image.qcow2
# │   ├── snp
# │   │   └── image.qcow2
# │   │   └── OVMF.fd
# │   │   └── sev-snp-measure
# │   ├── sev
# │   ├── es
# │   └── tdx
# └── steps

# Root
export SIMPLICITEE_HOME_DIR=$(printenv HOME)/.simplicitee

# Attestation
export SIMPLICITEE_ATTESTATION_DIR=$SIMPLICITEE_HOME_DIR/attestation
export SIMPLICITEE_TRUSTEE_DIR=$SIMPLICITEE_ATTESTATION_DIR/trustee
export SIMPLICITEE_KBS_CONFIG_FILE=$SIMPLICITEE_ATTESTATION_DIR/kbs_config.toml
export SIMPLICITEE_AA_FILE=$SIMPLICITEE_ATTESTATION_DIR/aa.toml
export SIMPLICITEE_CDH_FILE=$SIMPLICITEE_ATTESTATION_DIR/cdh.toml
export SIMPLICITEE_UNLOCK_DISKS_SCRIPT=$SIMPLICITEE_ATTESTATION_DIR/unlock_disks.sh
export SIMPLICITEE_RESOURCE_POLICY_FILE=$SIMPLICITEE_ATTESTATION_DIR/resource_policy.rego
export SIMPLICITEE_ATTESTATION_POLICY_FILE=$SIMPLICITEE_ATTESTATION_DIR/attestation_policy.rego
export SIMPLICITEE_AS_PORT=50004
export SIMPLICITEE_KBS_PORT=4433
export SIMPLICITEE_RVPS_PORT=50003

# Images
export SIMPLICITEE_IMAGES_DIR=$SIMPLICITEE_HOME_DIR/images
export SIMPLICITEE_IMAGE_NAME="image.qcow2"
export SIMPLICITEE_DIRECT_KERNEL="vmlinuz"
export SIMPLICITEE_DIRECT_INITRD="initramfs.cpio"
export SIMPLICITEE_NOCC_DIR=$SIMPLICITEE_IMAGES_DIR/nocc
export SIMPLICITEE_SNP_DIR=$SIMPLICITEE_IMAGES_DIR/snp
export SIMPLICITEE_SEV_DIR=$SIMPLICITEE_IMAGES_DIR/sev
export SIMPLICITEE_ES_DIR=$SIMPLICITEE_IMAGES_DIR/es
export SIMPLICITEE_TDX_DIR=$SIMPLICITEE_IMAGES_DIR/tdx
export SIMPLICITEE_TARGET_TEES=("nocc" "snp" "sev" "es" "tdx")

# Steps
export SIMPLICITEE_STEPS_DIR=$SIMPLICITEE_HOME_DIR/steps