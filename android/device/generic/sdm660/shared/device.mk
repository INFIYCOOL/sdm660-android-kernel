#
# Copyright (C) 2014 The Android Open-Source Project
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#

# copied from crosshatch
# setup dalvik vm configs
$(call inherit-product, frameworks/native/build/phone-xhdpi-2048-dalvik-heap.mk)

# Enable updating of APEXes
$(call inherit-product, $(SRC_TARGET_DIR)/product/updatable_apex.mk)

# Device overlay
DEVICE_PACKAGE_OVERLAYS := $(LOCAL_PATH)/overlay

# Build and run only ART
PRODUCT_RUNTIMES := runtime_libart_default

PRODUCT_SHIPPING_API_LEVEL := 29
ifneq ($(filter tulip tulip_demo lineage_tulip,$(TARGET_PRODUCT)),)
PRODUCT_OTA_ENFORCE_VINTF_KERNEL_REQUIREMENTS := true
else
PRODUCT_OTA_ENFORCE_VINTF_KERNEL_REQUIREMENTS := false
endif

# Enable Scoped Storage related
$(call inherit-product, $(SRC_TARGET_DIR)/product/emulated_storage.mk)

# Keep the legacy aggregate for Whyred; LineageOS 24 has no vndk-sp provider.
ifeq ($(filter tulip tulip_demo lineage_tulip,$(TARGET_PRODUCT)),)
PRODUCT_PACKAGES := vndk-sp
endif

# HACK: Avoid usb crash
PRODUCT_PRODUCT_PROPERTIES := \
    persist.adb.nonblocking_ffs=0 \
    ro.adb.nonblocking_ffs=0

# Media DRM
ifneq ($(filter tulip tulip_demo lineage_tulip,$(TARGET_PRODUCT)),)
# The AOSP service installs its own IDrmFactory/clearkey fragment and init RC.
PRODUCT_PACKAGES += android.hardware.drm-service.clearkey
else
PRODUCT_PACKAGES += \
    android.hardware.drm@1.0-impl \
    android.hardware.drm@1.0-service
endif

# Display
ifneq ($(filter tulip tulip_demo lineage_tulip,$(TARGET_PRODUCT)),)
# The EGL loader selects the three vendor EGL/GLES drivers by suffix.
PRODUCT_VENDOR_PROPERTIES += ro.hardware.egl=mesa
PRODUCT_PACKAGES += libEGL_mesa libGLESv1_CM_mesa libGLESv2_mesa libgallium_dri
else
PRODUCT_PACKAGES += libGLES_mesa
endif

PRODUCT_PROPERTY_OVERRIDES += \
    ro.hardware.gralloc=minigbm_msm \
    debug.sf.no_hw_vsync=1 \
    ro.opengles.version=196609

#
# Hardware Composer HAL
#
ifneq ($(filter tulip tulip_demo lineage_tulip,$(TARGET_PRODUCT)),)
# drm_hwcomposer ships its own AIDL service, RC and VINTF fragment.
PRODUCT_PACKAGES += android.hardware.composer.hwc3-service.drm
else
PRODUCT_PROPERTY_OVERRIDES += ro.hardware.hwcomposer=drm
PRODUCT_PACKAGES += \
    hwcomposer.drm \
    android.hardware.graphics.composer@2.3-impl \
    android.hardware.graphics.composer@2.3-service
endif

#
# Gralloc HAL
#
PRODUCT_PACKAGES += \
    gralloc.minigbm_msm \
    android.hardware.graphics.allocator@4.0-service.minigbm_msm \
    android.hardware.graphics.mapper@4.0-impl.minigbm_msm

# Use Launcher3QuickStep
PRODUCT_PACKAGES += Launcher3QuickStep

# Enable WiFi
# Tulip installs the generated Android 17 template through its Soong module.
PRODUCT_PACKAGES += \
    hostapd \
    libwpa_client \
    wpa_supplicant \
    $(if $(filter tulip tulip_demo lineage_tulip,$(TARGET_PRODUCT)),,wpa_supplicant.conf) \
    wificond

PRODUCT_PACKAGES += \
    qrtr-lookup \
    rmtfs \
    tqftpserv

# Tulip uses the in-kernel QRTR name service and SDM636 domain table.
ifeq ($(filter tulip tulip_demo lineage_tulip,$(TARGET_PRODUCT)),)
PRODUCT_PACKAGES += pd-mapper qrtr-ns qrtr-cfg
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/vendor/init.vendor.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.vendor.rc \
    $(LOCAL_PATH)/bin/start_remoteprocs.sh:$(TARGET_COPY_OUT_VENDOR)/bin/start_remoteprocs.sh
endif

# The mainline Tulip ath10k interface belongs to the Wi-Fi framework.
# Do not wait indefinitely for wlan0 or cycle it during association.
ifeq ($(filter tulip tulip_demo lineage_tulip,$(TARGET_PRODUCT)),)
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/etc/set_wlan_mac.rc:/system/etc/init/set_wlan_mac.rc \
    $(LOCAL_PATH)/bin/set_wlan_mac.sh:/system/bin/set_wlan_mac.sh
endif

PRODUCT_PROPERTY_OVERRIDES += \
    wifi.interface=wlan0 \
    wifi.supplicant_scan_interval=15

PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.wifi.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.wifi.xml \
    frameworks/native/data/etc/android.hardware.wifi.direct.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.wifi.direct.xml \
    $(LOCAL_PATH)/etc/wifi/wpa_supplicant_overlay.conf:$(TARGET_COPY_OUT_VENDOR)/etc/wifi/wpa_supplicant_overlay.conf \
    $(LOCAL_PATH)/etc/wifi/p2p_supplicant_overlay.conf:$(TARGET_COPY_OUT_VENDOR)/etc/wifi/p2p_supplicant_overlay.conf

# Enable BT
ifneq ($(filter tulip tulip_demo lineage_tulip,$(TARGET_PRODUCT)),)
# AOSP's AIDL service opens Linux HCI and installs its own VINTF fragment.
PRODUCT_PACKAGES += android.hardware.bluetooth-service.default
else
PRODUCT_PACKAGES += \
    android.hardware.bluetooth@1.1-service.btlinux
endif

PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.bluetooth.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.bluetooth.xml \
    frameworks/native/data/etc/android.hardware.bluetooth_le.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.bluetooth_le.xml

# Audio
PRODUCT_PACKAGES += \
    android.hardware.audio.service \
    android.hardware.audio@7.0-impl \
    android.hardware.audio.effect@7.0-impl

# The shared audio service loads this AIDL provider; it owns its VINTF fragment.
ifneq ($(filter tulip tulip_demo lineage_tulip,$(TARGET_PRODUCT)),)
PRODUCT_PACKAGES += android.hardware.bluetooth.audio-impl
else
PRODUCT_PACKAGES += android.hardware.bluetooth.audio@2.0-impl
endif

# Tulip has neither a sound_trigger.primary backend nor a separate audio.a2dp module.
ifeq ($(filter tulip tulip_demo lineage_tulip,$(TARGET_PRODUCT)),)
PRODUCT_PACKAGES += android.hardware.soundtrigger@2.2-impl
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/etc/audio_policy_configuration_bluetooth_legacy_hal.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio_policy_configuration_bluetooth_legacy_hal.xml \
    frameworks/av/services/audiopolicy/config/a2dp_audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/a2dp_audio_policy_configuration.xml \
    frameworks/av/services/audiopolicy/config/a2dp_in_audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/a2dp_in_audio_policy_configuration.xml
endif

# Build default audio HALs for bluetooth, remote submix and usb
PRODUCT_PACKAGES += \
    audio.bluetooth.default \
    audio.usb.default \
    audio.r_submix.default

# Build tinyalsa cli tools for debugging
PRODUCT_PACKAGES += \
    tinyplay2 \
    tinycap2 \
    tinymix2 \
    tinypcminfo2

# audio policy configuration
USE_XML_AUDIO_POLICY_CONF := 1
ifneq ($(filter tulip tulip_demo lineage_tulip,$(TARGET_PRODUCT)),)
PRODUCT_COPY_FILES += device/generic/sdm660/tulip/audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio_policy_configuration.xml
else
PRODUCT_COPY_FILES += $(LOCAL_PATH)/etc/audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio_policy_configuration.xml
endif
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/etc/public.libraries.txt:$(TARGET_COPY_OUT_VENDOR)/etc/public.libraries.txt \
    frameworks/av/services/audiopolicy/config/primary_audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/primary_audio_policy_configuration.xml \
    frameworks/av/services/audiopolicy/config/bluetooth_audio_policy_configuration_7_0.xml:$(TARGET_COPY_OUT_VENDOR)/etc/bluetooth_audio_policy_configuration.xml \
    frameworks/av/services/audiopolicy/config/r_submix_audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/r_submix_audio_policy_configuration.xml \
    frameworks/av/services/audiopolicy/config/usb_audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/usb_audio_policy_configuration.xml \
    frameworks/av/services/audiopolicy/config/default_volume_tables.xml:$(TARGET_COPY_OUT_VENDOR)/etc/default_volume_tables.xml \
    frameworks/av/services/audiopolicy/config/audio_policy_volumes.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio_policy_volumes.xml

# Copy media codecs config file
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/etc/media_codecs.xml:$(TARGET_COPY_OUT_VENDOR)/etc/media_codecs.xml \
    frameworks/av/media/libeffects/data/audio_effects.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio_effects.xml \
    frameworks/av/media/libstagefright/data/media_codecs_google_video.xml:$(TARGET_COPY_OUT_VENDOR)/etc/media_codecs_google_video.xml \
    frameworks/av/media/libstagefright/data/media_codecs_google_audio.xml:$(TARGET_COPY_OUT_VENDOR)/etc/media_codecs_google_audio.xml

PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/seccomp_policy/mediaswcodec.policy:$(TARGET_COPY_OUT_VENDOR)/etc/seccomp_policy/mediacodec.policy \
    $(LOCAL_PATH)/seccomp_policy/mediaswcodec.policy:$(TARGET_COPY_OUT_VENDOR)/etc/seccomp_policy/mediaswcodec.policy \
    $(LOCAL_PATH)/seccomp_policy/mediaextractor.policy:$(TARGET_COPY_OUT_VENDOR)/etc/seccomp_policy/mediaextractor.policy \

# Copy hardware config file(s)
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/etc/permissions/android.software.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.xml

# Keymaster
PRODUCT_PACKAGES += \
    android.hardware.keymaster@3.0-impl \
    android.hardware.keymaster@3.0-service

# Gatekeeper
PRODUCT_PACKAGES += \
    android.hardware.gatekeeper@1.0-service.software

# Tulip uses AIDL health; Whyred retains its legacy HIDL implementation.
ifneq ($(filter tulip tulip_demo lineage_tulip,$(TARGET_PRODUCT)),)
PRODUCT_PACKAGES += android.hardware.health-service.tulip
else
PRODUCT_PACKAGES += \
    android.hardware.health@2.1-service \
    android.hardware.health@2.1-impl-sdm660
endif


# mkbootimg host tool to build boot.img separately
PRODUCT_HOST_PACKAGES := \
    mkbootimg

# Whyred loads lights.whyred through the legacy service.
ifeq ($(filter tulip tulip_demo lineage_tulip,$(TARGET_PRODUCT)),)
PRODUCT_PACKAGES += \
    android.hardware.light@2.0-impl \
    android.hardware.light@2.0-service
endif

# Haptics
ifneq ($(filter tulip tulip_demo lineage_tulip,$(TARGET_PRODUCT)),)
PRODUCT_PACKAGES += android.hardware.vibrator-service.tulip
else
PRODUCT_PACKAGES += \
    android.hardware.vibrator@1.1-service.ff
endif

# Android's canonical vendor import, with permissions for Tulip's PM660L.
ifneq ($(filter tulip tulip_demo lineage_tulip,$(TARGET_PRODUCT)),)
PRODUCT_COPY_FILES += device/generic/sdm660/tulip/ueventd.rc:$(TARGET_COPY_OUT_VENDOR)/etc/ueventd.rc
else
PRODUCT_COPY_FILES += $(LOCAL_PATH)/ueventd.common.rc:$(TARGET_COPY_OUT_VENDOR)/ueventd.rc
endif

# Copy standard platform config files
PRODUCT_COPY_FILES +=  \
    frameworks/native/data/etc/android.software.cts.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.cts.xml \
    frameworks/native/data/etc/android.software.app_widgets.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.app_widgets.xml \
    frameworks/native/data/etc/android.software.backup.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.backup.xml \
    frameworks/native/data/etc/android.software.voice_recognizers.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.voice_recognizers.xml \
    frameworks/native/data/etc/android.hardware.ethernet.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.ethernet.xml \
    frameworks/native/data/etc/android.software.print.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.print.xml \
    frameworks/native/data/etc/android.hardware.usb.accessory.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.usb.accessory.xml \
    frameworks/native/data/etc/android.hardware.usb.host.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.usb.host.xml \
    frameworks/native/data/etc/android.software.device_admin.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.device_admin.xml

# Enable pin/pattern/password locking support
PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.software.secure_lock_screen.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.secure_lock_screen.xml

# Copy firmware files
$(call inherit-product-if-exists, $(LOCAL_PATH)/firmware/device.mk)

PRODUCT_SOONG_NAMESPACES += device/generic/sdm660
ifeq ($(filter tulip tulip_demo lineage_tulip,$(TARGET_PRODUCT)),)
PRODUCT_SOONG_NAMESPACES += external/mesa3d
endif
