# SPDX-License-Identifier: Apache-2.0
# Mainline Tulip product for LineageOS 24 (Android 17).
$(call inherit-product, device/generic/sdm660/tulip/tulip.mk)
# Tulip's base product uses full_base.mk, which omits the phone framework apps.
$(call inherit-product, $(SRC_TARGET_DIR)/product/telephony.mk)
$(call inherit-product, vendor/lineage/config/common_full_phone.mk)

PRODUCT_NAME := lineage_tulip
PRODUCT_DEVICE := tulip
PRODUCT_BRAND := Xiaomi
PRODUCT_MODEL := Redmi Note 6 Pro
PRODUCT_MANUFACTURER := Xiaomi
LINEAGE_BUILD := tulip
PRODUCT_ENFORCE_VINTF_MANIFEST := true
