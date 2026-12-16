PRODUCT_MAKEFILES := \
    tulip:$(LOCAL_DIR)/tulip/tulip.mk \
    tulip_demo:$(LOCAL_DIR)/tulip/tulip_demo.mk \
    lineage_tulip:$(LOCAL_DIR)/tulip/lineage_tulip.mk \
    whyred:$(LOCAL_DIR)/whyred/whyred.mk

COMMON_LUNCH_CHOICES := \
    tulip-userdebug \
    tulip_demo-userdebug \
    lineage_tulip-userdebug \
    whyred-userdebug
