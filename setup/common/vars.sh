# /home/USER/.simplicitee
# ├── attestation
# │   ├── aa_template.toml
# │   ├── cdh_template.toml
# │   ├── kbs_config.toml
# │   └── unlock_disks.sh
# │   ├── trustee
#           updated:
#           - kbs/config/private.key 
#           - kbs/config/public.key 
#           - kbs/config/docker-compose/kbs-config.toml
#           - target/release/kbs-client
# ├── images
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

# Images
export SIMPLICITEE_IMAGES_DIR=$SIMPLICITEE_HOME_DIR/images
export SIMPLICITEE_IMAGE_NAME="image.qcow2"
export SIMPLICITEE_NOCC_DIR=$SIMPLICITEE_IMAGES_DIR/nocc
export SIMPLICITEE_SNP_DIR=$SIMPLICITEE_IMAGES_DIR/snp
export SIMPLICITEE_SEV_DIR=$SIMPLICITEE_IMAGES_DIR/sev
export SIMPLICITEE_ES_DIR=$SIMPLICITEE_IMAGES_DIR/es
export SIMPLICITEE_TDX_DIR=$SIMPLICITEE_IMAGES_DIR/tdx
export SIMPLICITEE_TARGET_TEES=("snp" "sev" "es" "tdx")

# Steps
export SIMPLICITEE_STEPS_DIR=$SIMPLICITEE_HOME_DIR/steps