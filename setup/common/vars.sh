# Root
export STEE_HOME="${STEE_HOME:-$HOME/.simplicitee}"

# Attestation
export STEE_ATTESTATION_DIR=$STEE_HOME/attestation
export STEE_TRUSTEE_DIR=$STEE_ATTESTATION_DIR/trustee
export STEE_KBS_CONFIG_FILE=$STEE_ATTESTATION_DIR/kbs_config.toml
export STEE_AA_FILE=$STEE_ATTESTATION_DIR/aa.toml
export STEE_CDH_FILE=$STEE_ATTESTATION_DIR/cdh.toml
export STEE_UNLOCK_DISKS_SCRIPT=$STEE_ATTESTATION_DIR/unlock_disks.sh
export STEE_RESOURCE_POLICY_FILE=$STEE_ATTESTATION_DIR/resource_policy.rego
export STEE_ATTESTATION_POLICY_FILE=$STEE_ATTESTATION_DIR/attestation_policy.rego
export STEE_AS_PORT=50004
export STEE_KBS_PORT=4433
export STEE_RVPS_PORT=50003

# Images
export STEE_IMAGES_DIR=$STEE_HOME/images
export STEE_IMAGE_NAME="image.qcow2"
export STEE_DIRECT_KERNEL="vmlinuz"
export STEE_DIRECT_INITRD="initramfs.cpio"
export STEE_NOCC_DIR=$STEE_IMAGES_DIR/nocc
export STEE_SNP_DIR=$STEE_IMAGES_DIR/snp
export STEE_SEV_DIR=$STEE_IMAGES_DIR/sev
export STEE_ES_DIR=$STEE_IMAGES_DIR/es
export STEE_TDX_DIR=$STEE_IMAGES_DIR/tdx
export STEE_TARGET_TEES=("nocc" "snp" "sev" "es" "tdx")

# Steps
export STEE_STEPS_DIR=$STEE_HOME/steps