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
# Compile the driver's actual local release path against userspace stand-ins.
# Missing or renamed definitions must fail compilation, never skip the test.
sed -n '
    /^struct tulip_resident {$/,/^};$/p
    /^struct tulip_qsee_device {$/,/^};$/p
    /^struct tulip_qsee_file {$/,/^};$/p
    /^static struct tulip_resident \*tulip_resident_get(/,/^}$/p
    /^static void tulip_resident_put(/,/^}$/p
    /^static void tulip_drop_client(/,/^}$/p
    /^static bool tulip_keymaster(/,/^}$/p
    /^static int tulip_dispatch(/,/^}$/p
    /^static long tulip_ioctl(/,/^}$/p
' compat/tulip/tulip-qseecom.c > "$work/tulip-dispatch.h"
flags=(-Wall -Wextra -Werror -O2 -DTULIP_TEST_DISPATCH -I"$work" tests/tulip-qseecom-abi.c)
"${CC:-cc}" "${flags[@]}" -o "$work/host"
"$work/host"
run_arm() {
    local bits=$1 emulator=$2 binary=$3
    test -s "$binary"
    "$emulator" "$binary" | tee "$binary.log"
    grep -Fxq "PASS Xiaomi 4.19 $bits-bit UNLOAD_APP local client release" "$binary.log"
    grep -Fxq "PASS Xiaomi 4.19 QSEECom $bits-bit layout and bounded shared buffers" "$binary.log"
}
if [[ ${1:-} == --arm ]]; then
    arm-linux-gnueabihf-gcc -static "${flags[@]}" -o "$work/arm"
    aarch64-linux-gnu-gcc -static "${flags[@]}" -o "$work/arm64"
    run_arm 32 qemu-arm "$work/arm"
    run_arm 64 qemu-aarch64 "$work/arm64"
fi
