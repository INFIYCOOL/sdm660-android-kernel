# Stock uses physical ext4 partitions. Integrators with a retrofit super layout
# can select fstab.retrofit-f2fs for the five logical ext4 volumes and F2FS
# userdata. Pass TULIP_FSTAB to both product and board configuration.
TULIP_FSTAB ?= device/generic/sdm660/tulip/fstab.ramdisk
ifeq ($(notdir $(TULIP_FSTAB)),fstab.retrofit-f2fs)
# Android 16 reserves PRODUCT_RETROFIT_DYNAMIC_PARTITIONS for pre-29 A/B OTA.
PRODUCT_USE_DYNAMIC_PARTITIONS := true
PRODUCT_USE_DYNAMIC_PARTITION_SIZE := true
PRODUCT_BUILD_SUPER_PARTITION := true
# These are existing F2FS volumes outside LP. No image sizes are known.
PRODUCT_BUILD_USERDATA_IMAGE := false
PRODUCT_BUILD_CACHE_IMAGE := false
endif

PRODUCT_COPY_FILES := \
    $(TULIP_FSTAB):$(TARGET_COPY_OUT_RAMDISK)/fstab.tulip \
    $(TULIP_FSTAB):$(TARGET_COPY_OUT_VENDOR)/etc/fstab.tulip \
    device/generic/sdm660/tulip/init.modules.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.modules.rc \
    device/generic/sdm660/tulip/audio.tulip.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio.tulip.xml \
    device/generic/sdm660/tulip/init.tulip.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/hw/init.tulip.rc \
    device/generic/sdm660/shared/init.sdm660.usb.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/hw/init.tulip.usb.rc

# pm8941_pwrkey, pm8941_resin and gpio-keys use Android's Generic.kl.
# The old shared PC keyboard layout contains obsolete WAKE_DROPPED flags.

# Tulip TinyHAL and the binder service for the PM660L backlight and status LED.
PRODUCT_PACKAGES := audio.primary.tulip
PRODUCT_PACKAGES += tulip-wpa-supplicant-conf
PRODUCT_PACKAGES += android.hardware.lights-service.tulip

# Physical telemetry/critical-trip bring-up only. Graded mitigation and skin
# policy are incomplete, so this is not a default Android thermal provider.
ifeq ($(TULIP_EXPERIMENTAL_THERMAL),true)
PRODUCT_PACKAGES += android.hardware.thermal-service.tulip
endif

PRODUCT_PACKAGES += android.hardware.ir-service.tulip
PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.consumerir.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.consumerir.xml

# Android 16 toolbox installs /system/bin/modprobe for init.modules.rc.
PRODUCT_PACKAGES += toolbox

# cfg80211 validates this database against the kernel's regulatory keys.
PRODUCT_COPY_FILES += \
    device/generic/sdm660/tulip/wireless-regdb/regulatory.db:$(TARGET_COPY_OUT_VENDOR)/firmware/regulatory.db \
    device/generic/sdm660/tulip/wireless-regdb/regulatory.db.p7s:$(TARGET_COPY_OUT_VENDOR)/firmware/regulatory.db.p7s \
    device/generic/sdm660/tulip/wireless-regdb/LICENSE:$(TARGET_COPY_OUT_VENDOR)/etc/wireless-regdb/LICENSE

# Firmware staged from YOUR stock images by scripts/stage-firmware.sh (not redistributed)
ifeq ($(TULIP_QSEE_LOADER_FILES),true)
_tulip_loader_staged :=
-include device/generic/sdm660/tulip/firmware/device.mk
ifneq ($(_tulip_loader_staged),true)
$(error Run scripts/stage-firmware.sh for Tulip before enabling TULIP_QSEE_LOADER_FILES)
endif
else
$(call inherit-product-if-exists, device/generic/sdm660/tulip/firmware/device.mk)
endif

# Exclude base_vendor.mk's obsolete API-29 ConfigStore service.
PRODUCT_PACKAGES += disable_configstore.tulip
