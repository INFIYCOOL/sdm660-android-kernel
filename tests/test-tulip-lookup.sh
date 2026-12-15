#!/usr/bin/env bash
# Run the actual staged lookup response checks on synthetic SCM replies.
set -euo pipefail
cd "$(dirname "$0")/.."
src=drivers/firmware/qcom/qcom_scm.c
base=handoff/tulip-7.3.8/driver-5b/driver-5/kernel-base/$src
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$work/$(dirname "$src")"
cp "$base" "$work/$src"
patches=("$PWD"/patches/{0018-misc-tulip-qseecom,0021-firmware-qcom-check-tulip-app-id}.patch)
(
    cd "$work"
    git apply --include="$src" --whitespace=error-all "${patches[@]}"
    sed -n '/^struct qcom_scm_qseecom_resp {/,/^enum qcom_scm_qseecom_tz_owner {/p' "$src" | sed '$d' > types.h
    sed -n '/^int qcom_scm_qseecom_app_get_id(/,/^}/p' "$src" | sed '1,/status = qcom_scm_qseecom_call/d' > lookup.h
    git apply --reverse --include="$src" "${patches[1]}" "${patches[0]}"
)
cmp "$base" "$work/$src"
for cc in gcc clang; do
    for gated in 0 1; do
        "$cc" -std=gnu11 -O1 -Wall -Wextra -Werror -fsanitize=undefined -fno-sanitize-recover=all \
            -I"$work" -DCONFIG_TULIP_QSEECOM=$gated tests/tulip-lookup.c -o "$work/test"
        "$work/test"
    done
done
