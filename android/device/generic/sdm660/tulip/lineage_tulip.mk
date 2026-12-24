# LineageOS 24 / Android 17 bring-up product for Tulip.
# Inherits the mainline Tulip product and Lineage's full phone configuration.
$(call inherit-product, device/generic/sdm660/tulip/tulip.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/telephony.mk)
$(call inherit-product, vendor/lineage/config/common_full_phone.mk)

# Lineage's generic kernel task is bypassed; our build/tasks/kernel.mk packages
# the CI prebuilt kernel and selected panel DTB. TARGET_NO_KERNEL stays false.
TARGET_NO_KERNEL_OVERRIDE := true

PRODUCT_NAME := lineage_tulip
PRODUCT_DEVICE := tulip
PRODUCT_BRAND := Xiaomi
PRODUCT_MODEL := Redmi Note 6 Pro
PRODUCT_MANUFACTURER := Xiaomi
