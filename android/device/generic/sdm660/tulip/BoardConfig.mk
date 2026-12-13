include device/generic/sdm660/shared/BoardConfig.mk

# The demo must expose policy failures; the separate bring-up target retains its existing default.
ifneq ($(filter tulip_demo true,$(TARGET_PRODUCT) $(TULIP_SELINUX_ENFORCING)),)
BOARD_KERNEL_CMDLINE := $(filter-out androidboot.selinux=permissive,$(BOARD_KERNEL_CMDLINE))
endif
BOARD_SEPOLICY_DIRS += device/generic/sdm660/tulip/sepolicy

TARGET_BOOTLOADER_BOARD_NAME := tulip
TARGET_BOARD_PLATFORM := sdm660
TARGET_SCREEN_DENSITY := 440
TARGET_OTA_ASSERT_DEVICE := tulip

# eMMC controller from sdm630.dtsi (mmc@c0c4000); SD card is mmc@c084000
BOARD_KERNEL_CMDLINE += androidboot.boot_devices=soc@0/c0c4000.mmc androidboot.hardware=tulip
ifeq ($(notdir $(TULIP_FSTAB)),fstab.retrofit-f2fs)
BOARD_KERNEL_CMDLINE := $(filter-out androidboot.selinux=permissive,$(BOARD_KERNEL_CMDLINE))
BOARD_KERNEL_CMDLINE += androidboot.super_partition=system
endif

# Sizes from LineageOS device tree for this phone (stock partition layout)
BOARD_SYSTEMIMAGE_PARTITION_SIZE := 3221225472
BOARD_VENDORIMAGE_PARTITION_SIZE := 2147483648

# LK uses a single boot ramdisk. Stage entropy, input, PMIC and board drivers before vendor.
TARGET_KERNEL_USE ?= mainline
TULIP_KMOD_DIR := device/generic/sdm660/shared/prebuilt-kernel/android-$(TARGET_KERNEL_USE)/modules
TULIP_MODULES := $(shell cat device/generic/sdm660/tulip/modules.all)
TULIP_EARLY_MODULES := $(shell cat device/generic/sdm660/tulip/modules.early)
BOARD_VENDOR_KERNEL_MODULES := $(addprefix $(TULIP_KMOD_DIR)/,$(addsuffix .ko,$(TULIP_MODULES)))
BOARD_GENERIC_RAMDISK_KERNEL_MODULES := $(addprefix $(TULIP_KMOD_DIR)/,$(addsuffix .ko,$(TULIP_EARLY_MODULES)))
# modules_install already signed these objects. Stripping would change their bytes.
BOARD_DO_NOT_STRIP_GENERIC_RAMDISK_MODULES := true
BOARD_DO_NOT_STRIP_VENDOR_MODULES := true
