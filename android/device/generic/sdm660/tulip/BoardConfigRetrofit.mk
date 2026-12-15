# Only for a reviewed single-device, single-group layout. With image data,
# lpmake writes split files for multiple devices and needs a directory target.
ifneq ($(strip $(TULIP_LP_BLOCK_DEVICES)),system)
$(error Confirm TULIP_LP_BLOCK_DEVICES=system from the actual LP backing table)
endif

# Check decimal byte counts before using the group name in Make variables.
# Android's math_gt cannot compare ten-digit sizes. Reserve at least 1 MiB
# for the standard lpmake metadata and initial alignment. Image fit is checked
# independently by check_partition_sizes and lpmake.
_tulip_quote = '$(subst ','"'"',$(1))'
_tulip_group := $(shell LC_ALL=C awk 'BEGIN { \
    if (ARGV[1] ~ /^[a-zA-Z0-9_-]+$$/ && length(ARGV[1]) <= 36 && ARGV[1] != "default" && \
        ARGV[2] ~ /^[1-9][0-9]*$$/ && length(ARGV[2]) <= 15 && ARGV[2] % 4096 == 0 && \
        ARGV[3] ~ /^[1-9][0-9]*$$/ && length(ARGV[3]) <= 15 && ARGV[3] % 512 == 0 && \
        ARGV[2] - ARGV[3] >= 1048576) print toupper(ARGV[1]); exit }' \
    $(call _tulip_quote,$(TULIP_LP_GROUP)) $(call _tulip_quote,$(TULIP_LP_SYSTEM_BYTES)) \
    $(call _tulip_quote,$(TULIP_LP_GROUP_BYTES)))
ifeq ($(_tulip_group),)
$(error Supply reviewed TULIP_LP_GROUP, TULIP_LP_SYSTEM_BYTES and TULIP_LP_GROUP_BYTES with room for metadata)
endif

# core/config.mk derives the combined partition list and appends the boot
# argument for a non-default metadata device. /metadata on logdump is separate.
BOARD_SUPER_PARTITION_METADATA_DEVICE := system
BOARD_SUPER_PARTITION_BLOCK_DEVICES := system
BOARD_SUPER_PARTITION_SIZE := $(TULIP_LP_SYSTEM_BYTES)
BOARD_SUPER_PARTITION_SYSTEM_DEVICE_SIZE := $(TULIP_LP_SYSTEM_BYTES)
BOARD_SUPER_PARTITION_GROUPS := $(TULIP_LP_GROUP)
ifneq ($(BOARD_SUPER_PARTITION_METADATA_DEVICE):$(BOARD_SUPER_PARTITION_BLOCK_DEVICES),system:system)
$(error Tulip single-file super requires system as its only backing and metadata device)
endif
ifneq ($(BOARD_SUPER_PARTITION_SIZE):$(BOARD_SUPER_PARTITION_SYSTEM_DEVICE_SIZE),$(TULIP_LP_SYSTEM_BYTES):$(TULIP_LP_SYSTEM_BYTES))
$(error Conflicting Tulip LP geometry)
endif
ifneq ($(BOARD_SUPER_PARTITION_GROUPS),$(TULIP_LP_GROUP))
$(error Conflicting Tulip LP group)
endif
ifneq (,$(strip $(BOARD_$(_tulip_group)_SIZE) $(BOARD_$(_tulip_group)_PARTITION_LIST)))
$(error Tulip LP group collides with an existing board variable)
endif
BOARD_$(_tulip_group)_SIZE := $(TULIP_LP_GROUP_BYTES)
BOARD_$(_tulip_group)_PARTITION_LIST := system system_ext product vendor odm

TARGET_COPY_OUT_PRODUCT := product
TARGET_COPY_OUT_SYSTEM_EXT := system_ext
TARGET_COPY_OUT_ODM := odm
BOARD_PRODUCTIMAGE_FILE_SYSTEM_TYPE := ext4
BOARD_SYSTEM_EXTIMAGE_FILE_SYSTEM_TYPE := ext4
BOARD_ODMIMAGE_FILE_SYSTEM_TYPE := ext4
BOARD_CACHEIMAGE_FILE_SYSTEM_TYPE := f2fs
BOARD_USERDATAIMAGE_FILE_SYSTEM_TYPE := f2fs
ifneq ($(PRODUCT_BUILD_CACHE_IMAGE):$(PRODUCT_BUILD_USERDATA_IMAGE),false:false)
$(error Tulip retrofit has no reviewed cache or userdata image sizes)
endif
ifneq (,$(filter false,$(foreach p,SYSTEM SYSTEM_EXT PRODUCT VENDOR ODM,$(PRODUCT_BUILD_$(p)_IMAGE))))
$(error Tulip retrofit requires all five logical images)
endif
ifneq (,$(strip $(foreach p,SYSTEM SYSTEM_EXT PRODUCT VENDOR ODM,$(BOARD_$(p)IMAGE_PARTITION_SIZE))))
$(error Tulip logical images require dynamic sizing)
endif
