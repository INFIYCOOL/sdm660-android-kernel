#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
driver=handoff/tulip-7.3.8/driver-5b/driver-5
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
sed -n '/^struct qcom_scm_qseecom_resp {/,/^enum qcom_scm_qseecom_tz_cmd_info {/p' \
    "$driver/kernel-base/drivers/firmware/qcom/qcom_scm.c" | sed '$d' > "$tmp/qsee-types.h"
for compiler in gcc clang; do
    "$compiler" -std=gnu11 -O1 -Wall -Wextra -Werror -fsanitize=undefined \
        -fno-sanitize-recover=all -I"$tmp" -I"$driver/sprint/elara/cmnlib" \
        tests/test-tulip-scm.c -o "$tmp/test"
    "$tmp/test"
done
