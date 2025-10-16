.PHONY: uninstall att_build att_start att_stop att_clean image

# Variables
IMAGE_URL?=https://cloud-images.ubuntu.com/plucky/current/plucky-server-cloudimg-amd64.img
IMAGE_GB_SIZE?=30
# nocc | sev | es | snp | tdx
# TARGET_TEE?=snp
# HOST_IP?=127.0.0.1

# Global
init: .init.stamp
.init.stamp:
	./setup.sh init "$(HOST_IP)"
	@touch $@

uninstall:
	./setup.sh uninstall
	@rm -f .init.stamp

# Attestation components
att_build: init
	./attestation.sh build

att_start: init
	./attestation.sh start

att_stop: init
	./attestation.sh stop

att_status: init
	./attestation.sh status

att_clean: init
	./attestation.sh clean

# Image components
image_fetch: init
	URL="$(IMAGE_URL)" ./image/image.sh fetch

image_grow: init
	SIZE_GB="$(IMAGE_GB_SIZE)" ./image/image.sh grow

# TARGET_TEE can be empty | nocc | sev | es | snp | tdx
image_clean: init
	TARGET_TEE="$(TARGET_TEE)" ./image/image.sh clean

# TARGET_TEE can be nocc | sev | es | snp | tdx
image_bake: init
# 	TARGET_TEE="$(TARGET_TEE)" ./image/image.sh bake
	TARGET_TEE="$(TARGET_TEE)" ./image/image.sh shrink

# TARGET_TEE can be nocc | sev | es | snp | tdx
image_build_boot: init
	TARGET_TEE="$(TARGET_TEE)" ./image/image.sh build_boot