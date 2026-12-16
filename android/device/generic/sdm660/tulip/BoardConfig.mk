include device/generic/sdm660/shared/BoardConfig.mk

# Mainline ath10k uses nl80211, without qcacld private driver commands.
BOARD_WLAN_DEVICE := wlan0
BOARD_HOSTAPD_PRIVATE_LIB :=
BOARD_WPA_SUPPLICANT_PRIVATE_LIB :=
# Use the AIDL supplicant's own init fragment and Wi-Fi uid/capabilities.
WIFI_HIDL_UNIFIED_SUPPLICANT_SERVICE_RC_ENTRY := true

# Keep Android's enforcing default for every Tulip layout, including userdebug.
BOARD_KERNEL_CMDLINE := $(filter-out androidboot.selinux=permissive,$(BOARD_KERNEL_CMDLINE))
BOARD_SEPOLICY_DIRS += device/generic/sdm660/tulip/sepolicy
DEVICE_FRAMEWORK_COMPATIBILITY_MATRIX_FILE += device/generic/sdm660/tulip/framework_matrix_kernel.xml

TARGET_BOOTLOADER_BOARD_NAME := tulip
TARGET_BOARD_PLATFORM := sdm660
TARGET_SCREEN_DENSITY := 440
TARGET_OTA_ASSERT_DEVICE := tulip

# eMMC controller from sdm630.dtsi (mmc@c0c4000); SD card is mmc@c084000
BOARD_KERNEL_CMDLINE += androidboot.boot_devices=soc@0/c0c4000.mmc androidboot.hardware=tulip
# Both layouts are A-only. Android 16 defaults an empty AB_OTA_UPDATER to true.
AB_OTA_UPDATER := false
ifneq ($(AB_OTA_UPDATER),false)
$(error Tulip requires AB_OTA_UPDATER=false)
endif
ifneq (,$(filter true,$(PRODUCT_RETROFIT_DYNAMIC_PARTITIONS) $(PRODUCT_VIRTUAL_AB_OTA) \
    $(PRODUCT_VIRTUAL_AB_OTA_RETROFIT) $(PRODUCT_VIRTUAL_AB_COMPRESSION)))
$(error Tulip does not support retrofit OTA or Virtual A/B)
endif
ifneq (,$(filter androidboot.super_partition=%,$(BOARD_KERNEL_CMDLINE) $(BOARD_BOOTCONFIG)))
$(error Android core/config.mk owns androidboot.super_partition)
endif

ifeq ($(notdir $(TULIP_FSTAB)),fstab.retrofit-f2fs)
ifneq ($(PRODUCT_USE_DYNAMIC_PARTITIONS):$(PRODUCT_USE_DYNAMIC_PARTITION_SIZE):$(PRODUCT_BUILD_SUPER_PARTITION),true:true:true)
$(error Pass TULIP_FSTAB to both product and board configuration for dynamic images)
endif
include device/generic/sdm660/tulip/BoardConfigRetrofit.mk
else
ifneq (,$(filter true,$(PRODUCT_USE_DYNAMIC_PARTITIONS) $(PRODUCT_USE_DYNAMIC_PARTITION_SIZE) $(PRODUCT_BUILD_SUPER_PARTITION)))
$(error Dynamic images require fstab.retrofit-f2fs in both product and board configuration)
endif
# Stock image limits from LineageOS. LP backing capacities require separate evidence.
BOARD_SYSTEMIMAGE_PARTITION_SIZE := 3221225472
BOARD_VENDORIMAGE_PARTITION_SIZE := 2147483648
endif

# LK uses a single boot ramdisk. Stage entropy, input, PMIC and board drivers before vendor.
TARGET_KERNEL_USE ?= mainline
# The device task appends the selected DTB to the verified CI kernel.
# Avoid Lineage's separate source-build/prebuilt-copy task defining it again.
ifeq ($(TARGET_PRODUCT),lineage_tulip)
TARGET_NO_KERNEL_OVERRIDE := true
endif
TULIP_KMOD_DIR := device/generic/sdm660/shared/prebuilt-kernel/android-$(TARGET_KERNEL_USE)/modules
TULIP_MODULES := $(shell cat device/generic/sdm660/tulip/modules.all)
TULIP_EARLY_MODULES := $(shell cat device/generic/sdm660/tulip/modules.early)
BOARD_VENDOR_KERNEL_MODULES := $(addprefix $(TULIP_KMOD_DIR)/,$(addsuffix .ko,$(TULIP_MODULES)))
BOARD_GENERIC_RAMDISK_KERNEL_MODULES := $(addprefix $(TULIP_KMOD_DIR)/,$(addsuffix .ko,$(TULIP_EARLY_MODULES)))
# modules_install already signed these objects. Stripping would change their bytes.
BOARD_DO_NOT_STRIP_GENERIC_RAMDISK_MODULES := true
BOARD_DO_NOT_STRIP_VENDOR_MODULES := true
