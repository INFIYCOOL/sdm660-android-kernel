#!/usr/bin/env bash
# Use Google's AOSP API 36 r02 ARM64 generic first-stage init on Tulip.
set -euo pipefail
if (( $# < 4 || $# > 5 )); then
    echo "Usage: $0 KERNEL_DIR SDK_RAMDISK.img OUTPUT.img physical|logical|mixed|retrofit [LP_METADATA_PARTITION]" >&2
    exit 2
fi
repo=$(cd "$(dirname "$0")/.." && pwd)
kernel=$(realpath "$1")
sdk=$(realpath "$2")
out=$(realpath -m "$3")
device="$repo/android/device/generic/sdm660/tulip"
# The SDM660 tree rewrites rdinit= as rd_nit=. The kernel already defaults to /init.
cmdline="console=tty0 printk.devkmsg=on ignore_loglevel panic=5"
# Direct firmware requests after the vendor mount use the same path as the Android product.
cmdline+=" firmware_class.path=/vendor/firmware/"
cmdline+=" androidboot.hardware=tulip androidboot.boot_devices=soc@0/c0c4000.mmc"
case "$4:$#" in
    physical:4) fstab="$device/fstab.ramdisk" ;;
    retrofit:5)
        [[ $5 == system ]] || { echo "Tulip retrofit expects LP metadata on system" >&2; exit 2; }
        fstab="$device/fstab.retrofit"
        cmdline+=" androidboot.super_partition=system" ;;
    logical:5|mixed:5)
        [[ $5 =~ ^[a-zA-Z0-9_-]+$ ]] || { echo "Invalid LP metadata partition name" >&2; exit 2; }
        fstab="$device/fstab.logical"
        if [[ $4 == mixed ]]; then fstab="$device/fstab.logical-system-physical-vendor"; fi
        cmdline+=" androidboot.super_partition=$5" ;;
    *) echo "Use physical, or logical/mixed/retrofit followed by the partition containing LP metadata." >&2; exit 2 ;;
esac
fstab=$(realpath "${TULIP_FSTAB:-$fstab}")
mkdir -p "$(dirname "$out")"
stage=$(mktemp -d "$(dirname "$out")/.android-boot.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
printf '%s  %s\n' 216cc9bc4f4ade4a1b300b6d79e6907f07517d61d131b91dac2bad70854f901c "$sdk" | sha256sum -c -
lz4 -dc "$sdk" > "$stage/sdk.cpio"
# The SDK ramdisk concatenates generic and emulator-specific archives. libarchive
# reads up to the first trailer, preserving Android's /init and /dev nodes.
bsdtar -tf "$stage/sdk.cpio" > "$stage/sdk-entries"
if grep -Eq 'ranchu|^(\./)?lib/modules(/|$)' "$stage/sdk-entries"; then
    echo "Unexpected emulator contents in base SDK archive" >&2; exit 1
fi
root="$stage/board"
mkdir -p "$root/first_stage_ramdisk"
board_fstab="$root/first_stage_ramdisk/fstab.tulip"
if [[ -n ${TULIP_FSTAB:-} ]]; then
    install -m 0644 "$fstab" "$board_fstab"
else
    # A bring-up ramdisk must not supply a guessed userdata formatting or encryption policy.
    awk '$5 ~ /(^|,)first_stage_mount(,|$)/' "$fstab" > "$board_fstab"
    test -s "$board_fstab"
    chmod 0644 "$board_fstab"
fi
source "$repo/scripts/tulip-firmware.sh"
stage_tulip_gpu_firmware "$stage" "$root"
if [[ -f "$kernel/modules.tar" ]]; then
    python3 -I -B "$repo/scripts/stage-tulip-early-modules.py" "$kernel" "$root"
fi
bsdtar --format=newc --uid 0 --gid 0 -cf "$stage/ramdisk.cpio" "@$stage/sdk.cpio" \
    -C "$root" first_stage_ramdisk lib
bsdtar -xOf "$stage/ramdisk.cpio" init | sha256sum | grep -q '^791508ed71b84ee8869417ee751966d3bf337ec6a2b99cd34f1d34cc3ec6119b '
if [[ -d "$root/lib/modules" ]]; then
    # Verify the signed kernel objects and the load list after repacking.
    for file in "$root"/lib/modules/*/{*.ko,modules.load,modules.dep}; do
        bsdtar -xOf "$stage/ramdisk.cpio" "${file#"$root"/}" | cmp -s - "$file"
    done
fi
gzip -n -9 < "$stage/ramdisk.cpio" > "$stage/ramdisk.gz"
dtb="$kernel/sdm636-xiaomi-tulip-shenchao.dtb"
TMPDIR="$stage" CMDLINE="$cmdline" bash "$repo/scripts/make-bootimg.sh" \
    --kernel "$kernel/Image.gz" --dtb "$dtb" --ramdisk "$stage/ramdisk.gz" --out "$stage/boot.img"
python3 "$repo/scripts/verify-bootimg.py" "$stage/boot.img" --image "$kernel/Image.gz" \
    --dtb "$dtb" --test-init --expect-page 4096 --exact-ids \
    --expect-msm-id '0x159 0' --expect-board-id '0x40008 0'
mv "$stage/boot.img" "$out"
sha256sum "$out"
