ifneq ($(filter tulip whyred, $(TARGET_DEVICE)),)

# Prebuilt mainline kernel produced by CI (see kernel/ci/build-kernel.yml in the port repo).
# Drop Image.gz and the DTBs into shared/prebuilt-kernel/android-$(TARGET_KERNEL_USE)/.
PREBUILT_KDIR := device/generic/sdm660/shared/prebuilt-kernel/android-$(TARGET_KERNEL_USE)
IMAGE_GZ := $(PREBUILT_KDIR)/Image.gz

ifeq ($(TARGET_DEVICE),tulip)
TULIP_PANEL ?= $(if $(filter tulip_demo lineage_tulip,$(TARGET_PRODUCT)),shenchao,tianma)
ifeq ($(TULIP_PANEL),shenchao)
DTB_tulip := $(PREBUILT_KDIR)/sdm636-xiaomi-tulip-shenchao.dtb
else ifeq ($(TULIP_PANEL),tianma)
DTB_tulip := $(PREBUILT_KDIR)/sdm636-xiaomi-tulip.dtb
else
$(error Unknown TULIP_PANEL '$(TULIP_PANEL)'; use shenchao or tianma)
endif
endif
DTB_whyred := $(PREBUILT_KDIR)/sdm636-xiaomi-whyred-tianma.dtb $(PREBUILT_KDIR)/sdm636-xiaomi-whyred-shenchao.dtb
DTB := $(DTB_$(TARGET_DEVICE))

$(PRODUCT_OUT)/kernel: $(IMAGE_GZ) $(DTB)
	cat $(IMAGE_GZ) $(DTB) > $@

droidcore: $(PRODUCT_OUT)/kernel

endif
