$(call inherit-product, device/generic/sdm660/tulip/tulip.mk)

PRODUCT_NAME := tulip_demo
PRODUCT_DEVICE := tulip
PRODUCT_ENFORCE_VINTF_MANIFEST := true
PRODUCT_OTA_ENFORCE_VINTF_KERNEL_REQUIREMENTS := true
