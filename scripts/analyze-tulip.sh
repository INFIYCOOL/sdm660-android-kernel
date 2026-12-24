#!/usr/bin/env bash
# Use a freshly prepared source tree. Run on a build host with the ARM64 GCC tools and sparse.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
kdir=$(realpath "${1:?prepared kernel directory}")
logs=$(realpath -m "${2:?new report directory}")
mkdir "$logs"
export ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu-
cd "$kdir"
cp "$root/configs/sdm660_android_defconfig" arch/arm64/configs/
make sdm660_android_defconfig
make -s kernelrelease | tee "$logs/release"
grep -Fx '7.3.11-sdm660+' "$logs/release"
cp .config "$logs/defconfig.built"
# Build board-only changes on the same pinned sources as the phone kernel.
make -j"$(nproc)" qcom/sdm636-xiaomi-tulip{,-shenchao}.dtb 2>&1 | tee "$logs/dtb.log"
for panel in sdm636-xiaomi-tulip{,-shenchao}.dtb; do
    cp "arch/arm64/boot/dts/qcom/$panel" "$logs/$panel"
    cmp "$root/dtbs/$panel" "$logs/$panel"
done
sparse --version > "$logs/sparse.version"
test "$(scripts/checker-valid.sh sparse --arch=arm64 -mlittle-endian -m64)" = 1 || {
    echo "sparse lacks the required kernel extensions" >&2
    exit 1
}
git rev-parse HEAD > "$logs/upstream"
# Keep imported style debt visible separately from compiler and sparse findings.
for patch in "$root"/patches/[0-9][0-9][0-9][0-9]-*.patch; do
    report="$logs/$(basename "$patch" .patch).checkpatch"
    status=0
    scripts/checkpatch.pl --strict --no-tree --terse "$patch" > "$report" 2>&1 || status=$?
    if ((status > 1)); then cat "$report" >&2; exit "$status"; fi
    printf '%s: exit %d, %d lines\n' "$(basename "$patch")" "$status" "$(wc -l < "$report")"
done | tee "$logs/style-summary.txt"
objects=(
    net/netfilter/xt_quota2.o drivers/misc/uid_sys_stats.o fs/sync.o
    drivers/gpu/drm/panel/panel-novatek-nt36672a.o
    drivers/gpu/drm/msm/disp/dpu1/dpu_kms.o
    drivers/dma/qcom/bam_dma.o drivers/net/ipa/bam.o
    drivers/net/ipa/ipa_main.o drivers/net/ipa/ipa_interrupt.o
    drivers/net/ipa/data/ipa_data-v2.6L.o
    drivers/usb/gadget/configfs.o
)
make -j"$(nproc)" W=1 "${objects[@]}" 2>&1 | tee "$logs/gcc.log"
make -j"$(nproc)" C=2 CHECK=sparse "${objects[@]}" 2>&1 | tee "$logs/sparse.log"
for obj in "${objects[@]}"; do
    test -s "$obj"
    grep -Fq "CHECK   ${obj%.o}.c" "$logs/sparse.log" || {
        echo "sparse did not report checking ${obj%.o}.c" >&2
        exit 1
    }
done
if grep -Ei '(warning|error):' "$logs/gcc.log" "$logs/sparse.log" > "$logs/diagnostics.txt"; then
    cat "$logs/diagnostics.txt"
    exit 1
fi
