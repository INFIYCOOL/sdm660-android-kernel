# Stock uses physical ext4 partitions. Integrators with a retrofit super layout
# can select fstab.retrofit-f2fs for the five logical ext4 volumes and F2FS
# userdata. Pass TULIP_FSTAB to both product and board configuration.
TULIP_FSTAB ?= device/generic/sdm660/tulip/fstab.ramdisk
PRODUCT_COPY_FILES := \
    $(TULIP_FSTAB):$(TARGET_COPY_OUT_RAMDISK)/fstab.tulip \
    $(TULIP_FSTAB):$(TARGET_COPY_OUT_VENDOR)/etc/fstab.tulip \
    device/generic/sdm660/tulip/init.modules.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.modules.rc \
    device/generic/sdm660/tulip/audio.tulip.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio.tulip.xml \
    device/generic/sdm660/tulip/init.tulip.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/hw/init.tulip.rc \
    device/generic/sdm660/shared/init.sdm660.usb.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/hw/init.tulip.usb.rc \
    device/generic/sdm660/shared/key_layout.kl:$(TARGET_COPY_OUT_VENDOR)/usr/keylayout/tulip.kl

# Build generic Audio HAL
PRODUCT_PACKAGES := audio.primary.tulip

# Build generic lights HAL
PRODUCT_PACKAGES += lights.tulip

PRODUCT_PACKAGES += android.hardware.ir-service.tulip
PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.consumerir.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.consumerir.xml

# Android 16 toolbox installs /system/bin/modprobe for init.modules.rc.
PRODUCT_PACKAGES += toolbox

# Experimental AIDL thermal HAL (android.hardware.thermal V2). Default off:
# it reads the DT thermal zones, but severity thresholds and skin policy are
# uncalibrated and no cooling device is implemented until validated.
ifeq ($(TULIP_EXPERIMENTAL_THERMAL),true)
PRODUCT_PACKAGES += android.hardware.thermal-service.sdm660
endif

# Experimental AIDL power HAL (android.hardware.power V4). Default off: it
# advertises only no-op power modes until a userspace action is implemented.
ifeq ($(TULIP_EXPERIMENTAL_POWER),true)
PRODUCT_PACKAGES += android.hardware.power-service.sdm660
endif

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
