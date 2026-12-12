# Stock uses physical ext4 partitions. Integrators with a retrofit super layout
# can select fstab.logical or supply the fstab matching their image filesystems.
TULIP_FSTAB ?= device/generic/sdm660/tulip/fstab.ramdisk
PRODUCT_COPY_FILES := \
    $(TULIP_FSTAB):$(TARGET_COPY_OUT_RAMDISK)/fstab.tulip \
    $(TULIP_FSTAB):$(TARGET_COPY_OUT_VENDOR)/etc/fstab.tulip \
    $(LOCAL_PATH)/init.modules.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.modules.rc \
    device/generic/sdm660/tulip/audio.tulip.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio.tulip.xml \
    device/generic/sdm660/shared/init.sdm660.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.tulip.rc \
    device/generic/sdm660/shared/init.sdm660.usb.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.tulip.usb.rc \
    device/generic/sdm660/shared/key_layout.kl:$(TARGET_COPY_OUT_VENDOR)/usr/keylayout/tulip.kl

# Build generic Audio HAL
PRODUCT_PACKAGES := audio.primary.tulip

# Build generic lights HAL
PRODUCT_PACKAGES += lights.tulip

# Android 16 toolbox installs /system/bin/modprobe for init.modules.rc.
PRODUCT_PACKAGES += toolbox

# Firmware staged from YOUR stock images by scripts/stage-firmware.sh (not redistributed)
$(call inherit-product-if-exists, device/generic/sdm660/tulip/firmware/device.mk)
