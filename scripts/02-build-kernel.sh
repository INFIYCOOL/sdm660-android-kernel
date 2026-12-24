#!/usr/bin/env bash
# Build the Tulip kernel and its static diagnostic ramdisk from the repository root.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
kdir="${KDIR:-linux}"
out="${OUT:-out}"
export ARCH=arm64 CROSS_COMPILE="${CROSS_COMPILE:-aarch64-linux-gnu-}"
bash scripts/prepare-kernel.sh "$kdir"
cp configs/sdm660_android_defconfig "$kdir/arch/arm64/configs/"
make -C "$kdir" sdm660_android_defconfig
bash scripts/check-tulip-storage.sh "$kdir/.config"
make -C "$kdir" -j"${JOBS:-$(nproc)}" Image.gz qcom/sdm636-xiaomi-tulip.dtb qcom/sdm636-xiaomi-tulip-shenchao.dtb
mkdir -p "$out"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
"${CROSS_COMPILE}gcc" -static -Os -o "$tmp/init" tests/minimal-initramfs/init.c
(cd "$tmp" && printf 'init\n' | cpio -o -H newc | gzip -9) > "$out/initramfs.cpio.gz"
cp "$kdir/arch/arm64/boot/Image.gz" "$out/"
dtb="$kdir/arch/arm64/boot/dts/qcom/sdm636-xiaomi-tulip.dtb"
cp "$dtb" "$kdir/arch/arm64/boot/dts/qcom/sdm636-xiaomi-tulip-shenchao.dtb" "$out/"
cp "$kdir/.config" "$out/sdm660_android_defconfig.built"
cat "$out/Image.gz" "$dtb" > "$out/Image.gz-dtb-tulip"
bash scripts/make-bootimg.sh --kernel "$out/Image.gz" --dtb "$dtb" --ramdisk "$out/initramfs.cpio.gz" --out "$out/boot-tulip-test.img"
python3 scripts/verify-bootimg.py "$out/boot-tulip-test.img" --image "$out/Image.gz" --dtb "$dtb" --test-init --expect-page 4096 --exact-ids --expect-msm-id '0x159 0' --expect-board-id '0x40008 0'
