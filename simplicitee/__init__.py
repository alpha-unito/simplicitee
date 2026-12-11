import os

STEE_HOME = os.path.expanduser(os.environ.get("STEE_HOME", "~/.simplicitee"))
STEE_STEPS_FOLDER = os.path.join(STEE_HOME, "steps")
STEE_STEP_CONF_FILENAME = "conf.toml"

STEE_OVMF_NAME = "OVMF.fd"

STEE_IMAGE_NAME = "image.qcow2"
STEE_DIRECT_KERNEL = "vmlinuz"
STEE_DIRECT_INITRD = "initramfs.cpio"

STEE_ENC_IMAGE_NAME = "enc.qcow2"
STEE_ENC_DIRECT_KERNEL = "enc_vmlinuz"
STEE_ENC_DIRECT_INITRD = "enc_initramfs.cpio"

STEE_INTEG_IMAGE_NAME = "integ.qcow2"
STEE_INTEG_DIRECT_KERNEL = "integ_vmlinuz"
STEE_INTEG_DIRECT_INITRD = "integ_initramfs.cpio"

STEE_ROOT_LUKS_KEY_PATH = "/run/confidential-containers/cdh/luks-root.key"
STEE_ROOT_LUKS_INTEG_KEY_PATH = "/run/confidential-containers/cdh/luks-root-integ.key"

STEE_SNP_FOLDER = os.path.join(STEE_HOME, "images", "snp")
STEE_TDX_FOLDER = os.path.join(STEE_HOME, "images", "tdx")
