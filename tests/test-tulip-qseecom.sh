#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p out
work=$(mktemp -d "$PWD/out/tulip-abi.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
export TMPDIR="$work"
rev=889ecda6e9bd0ba709ef31521b9715602dbaa9c2
if [[ -n ${QSEECOM_UAPI:-} ]]; then
    cp "$QSEECOM_UAPI" "$work/qseecom.h"
else
    curl -fsSL --retry 3 --max-time 30 \
        "https://raw.githubusercontent.com/INFIYCOOL/android_kernel_xiaomi_sdm660_419/$rev/include/uapi/linux/qseecom.h" \
        -o "$work/qseecom.h"
fi
echo "203c76d43129154049e207bd5a81d0871460a7b67ec1e64a3b31fc44ffc27f91  $work/qseecom.h" | sha256sum -c -
flags=(-Wall -Wextra -Werror -O2 -I"$work" tests/tulip-qseecom-abi.c)
"${CC:-cc}" "${flags[@]}" -o "$work/host"
"$work/host"
if [[ ${1:-} == --arm ]]; then
    arm-linux-gnueabihf-gcc -static "${flags[@]}" -o "$work/arm"
    aarch64-linux-gnu-gcc -static "${flags[@]}" -o "$work/arm64"
    qemu-arm "$work/arm"
    qemu-aarch64 "$work/arm64"
fi
