#!/usr/bin/env bash
# Tulip userdata, early system volumes and Qualcomm VFAT firmware mounts.
set -euo pipefail
config=${1:?expected a generated kernel config}
[[ -r "$config" ]]
rc=0
for option in F2FS_FS F2FS_FS_SECURITY UNICODE QUOTA QFMT_V2 FS_ENCRYPTION \
              FS_ENCRYPTION_INLINE_CRYPT BLK_INLINE_ENCRYPTION BLK_INLINE_ENCRYPTION_FALLBACK \
              FS_VERITY EXT4_FS EXT4_FS_SECURITY EROFS_FS EROFS_FS_SECURITY BLK_DEV_DM \
              DM_SNAPSHOT BLK_DEV_LOOP VFAT_FS NLS_CODEPAGE_437 NLS_ISO8859_1 NLS_UTF8; do
    if ! grep -Fxq "CONFIG_$option=y" "$config"; then
        echo "Tulip storage requires built-in CONFIG_$option=y" >&2
        rc=1
    fi
done
exit "$rc"
