#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p out
work=$(mktemp -d "$PWD/out/tulip-hardware.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
export TMPDIR="$work"
hal=android/device/generic/sdm660/shared/hals
include="$work/include"
mkdir -p "$include"/{hardware,cutils,system}
# Only the two public hardware definitions are used by this host test.
touch "$include/cutils/native_handle.h" "$include/system/graphics.h"
for pair in include_all/hardware.h include_vendor/lights.h; do
    header=${pair#*/}
    dest="$include/hardware/$header"
    if [[ -n ${TULIP_HAL_HEADERS:-} ]]; then
        cp "$TULIP_HAL_HEADERS/hardware/$header" "$dest"
    else
        curl -fsSL --retry 2 "https://android.googlesource.com/platform/hardware/libhardware/+/refs/heads/android16-release/${pair%/*}/hardware/$header?format=TEXT" | base64 -d > "$dest"
    fi
done
(cd "$include/hardware" && sha256sum -c - <<'EOF'
05cc2f0108d6c87e36384380559943d34acd104e3c2ade9aeba4415cfb23aee8  hardware.h
bb538c0774a7652d6bc39fdc63fdd640d48e491ea60419b7ec0ae0b3247eef99  lights.h
EOF
)
panel="$work/backlight/backlight"
white="$work/leds/white:status"
mkdir -p "$panel" "$white" "$work/qcom-battery" "$work/pm660-charger"
printf '4095\n' > "$panel/max_brightness"
printf '511\n' > "$white/max_brightness"
printf '0\n' | tee "$white/brightness" > "$panel/brightness"
flags=(-O1 -Wall -Wextra -Werror -pthread)
"${CC:-cc}" "${flags[@]}" -I"$include" -I"$hal/liblight" -DTULIP_CLASS_ROOT="\"$work\"" \
    tests/tulip-lights.c -o "$work/lights"
timeout 12 "$work/lights"
"${CXX:-c++}" -std=c++17 "${flags[@]}" -I"$hal/health" -x c++ - -o "$work/health" <<'EOF'
#include "tulip-battery.h"
#include <cassert>
int main(int, char **argv) {
    std::string d = argv[1];
    std::ofstream(d + "/pm660-charger/status") << "Charging\n";
    assert(tulipBatteryStatus(d).empty());
    std::ofstream(d + "/qcom-battery/type") << "Battery\n";
    assert(tulipBatteryStatus(d).empty());
    std::ofstream(d + "/qcom-battery/status") << "Discharging\n";
    assert(tulipBatteryStatus(d) == d + "/qcom-battery/status");
    std::ofstream(d + "/qcom-battery/type") << "USB\n";
    assert(tulipBatteryStatus(d).empty());
}
EOF
"$work/health" "$work"
echo "PASS fuel gauge selection and missing or incorrect power supply"
ir=android/device/generic/sdm660/tulip/ir
"${CXX:-c++}" -std=c++17 "${flags[@]}" -I"$ir" tests/tulip-ir.cpp "$ir/transmitter.cpp" \
    -Wl,--wrap=open,--wrap=close,--wrap=ioctl,--wrap=write,--wrap=nanosleep -o "$work/ir"
timeout 5 "$work/ir"
echo "PASS IR carrier limits, LIRC timing, partial writes and device errors"
vibrator=android/device/generic/sdm660/tulip/vibrator
"${CXX:-c++}" -std=c++17 "${flags[@]}" -I"$vibrator" tests/tulip-vibrator.cpp "$vibrator/rumble.cpp" \
    -Wl,--wrap=opendir,--wrap=readdir,--wrap=dirfd,--wrap=closedir,--wrap=openat,--wrap=close,--wrap=ioctl,--wrap=write \
    -o "$work/vibrator"
timeout 5 "$work/vibrator"
