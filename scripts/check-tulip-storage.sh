#!/usr/bin/env bash
# Tulip F2FS 0x1499 userdata, 0x0499 cache, and ext4 logical partitions.
set -euo pipefail
config=${1:?expected a generated kernel config}
[[ -r "$config" ]]
rc=0
for option in F2FS_FS F2FS_FS_SECURITY UNICODE QUOTA QFMT_V2 FS_ENCRYPTION \
              FS_ENCRYPTION_INLINE_CRYPT FS_VERITY EXT4_FS EXT4_FS_SECURITY BLK_DEV_DM; do
    if ! grep -Fxq "CONFIG_$option=y" "$config"; then
        echo "Tulip storage requires built-in CONFIG_$option=y" >&2
        rc=1
    fi
done
exit "$rc"
