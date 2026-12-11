#!/usr/bin/env bash
set -euo pipefail
if (( $# != 3 )); then
    printf 'Usage: %s KERNEL_ARTIFACT_DIR LOCAL_FIRMWARE_DIR NEW_OUTPUT.img\n' "$0" >&2
    exit 2
fi
repo=$(cd "$(dirname "$0")/.." && pwd)
artifact=$(realpath -e -- "$1")
ADB_BUILD_CACHE=$(realpath -e -- "$2")
TULIP_FIRMWARE_OFFLINE=1
outdir=$(dirname -- "$3")
mkdir -p -- "$outdir"
outdir=$(realpath -- "$outdir")
out="$outdir/$(basename -- "$3")"
[[ ! -e $out && ! -L $out ]] || { printf 'Not overwriting %s\n' "$out" >&2; exit 1; }
stage=$(mktemp -d "$outdir/.tulip-gpu.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
kernel="$artifact/Image.gz"
dtb="$artifact/sdm636-xiaomi-tulip-shenchao.dtb"
base="$artifact/boot-tulip-shenchao-test.img"
verify=(python3 -I -B "$repo/scripts/verify-bootimg.py")
board=(--image "$kernel" --dtb "$dtb" --test-init --expect-page 4096 --exact-ids --expect-msm-id '0x159 0' --expect-board-id '0x40008 0')

read_ramdisk() {
    python3 -I -B - "$repo/scripts/verify-bootimg.py" "$1" "$2" <<'PY'
from pathlib import Path
import runpy, sys
image = Path(sys.argv[2]).read_bytes()
h = runpy.run_path(sys.argv[1])['parse_header'](image)
if (h['kernel_addr'], h['ramdisk_addr'], h['tags'], h['second_size'], h['page']) != (0x8000, 0x1000000, 0x100, 0, 4096):
    raise SystemExit('Expected the stock-offset Tulip v0 test image')
start, size, page = h['ramdisk_offset'], h['ramdisk_size'], h['page']
if len(image) != start + (size + page - 1) // page * page or any(image[start + size:]):
    raise SystemExit('Unexpected data after diagnostic ramdisk')
Path(sys.argv[3]).write_bytes(image[start:start + size])
print((image[64:576].split(b'\0', 1)[0] + image[608:1632].split(b'\0', 1)[0]).decode('ascii'))
PY
}

"${verify[@]}" "$base" "${board[@]}"
cmdline=$(read_ramdisk "$base" "$stage/base.cpio.gz")
bsdtar -tf "$stage/base.cpio.gz" > "$stage/entries"
if grep -Evq '^(\./?|(\./)?init)$' "$stage/entries"; then
    printf 'Expected the init-only serial diagnostic, not an ADB or Android ramdisk\n' >&2
    exit 1
fi
source "$repo/scripts/tulip-firmware.sh"
mkdir "$stage/root"
stage_tulip_gpu_firmware "$stage" "$stage/root"
gzip -dc -- "$stage/base.cpio.gz" > "$stage/ramdisk.cpio"
find "$stage/root/lib" -exec touch -d '@0' -- {} +
# Append to the original newc archive so its init and directory metadata survive unchanged.
(
    cd "$stage/root"
    find lib -print0 | LC_ALL=C sort -z | cpio --null --quiet --reproducible --owner=0:0 -o -A -H newc -F "$stage/ramdisk.cpio"
)
gzip -n -9 < "$stage/ramdisk.cpio" > "$stage/ramdisk.gz"
TMPDIR="$stage" BASE=0x0 PAGESIZE=4096 KERNEL_OFFSET=0x8000 RAMDISK_OFFSET=0x01000000 TAGS_OFFSET=0x100 CMDLINE="$cmdline" \
    bash "$repo/scripts/make-bootimg.sh" --kernel "$kernel" --dtb "$dtb" --ramdisk "$stage/ramdisk.gz" --out "$stage/boot.img"
"${verify[@]}" "$stage/boot.img" "${board[@]}"
packed_cmdline=$(read_ramdisk "$stage/boot.img" "$stage/packed.cpio.gz")
[[ $packed_cmdline == "$cmdline" ]] || { printf 'Boot command line changed\n' >&2; exit 1; }
bsdtar -xOf "$stage/base.cpio.gz" init > "$stage/serial-init"
check_member() { bsdtar -xOf "$stage/packed.cpio.gz" "$1" | cmp - "$stage/$2"; }
check_member init serial-init
check_member lib/firmware/qcom/a530_pm4.fw a530_pm4.fw
check_member lib/firmware/qcom/a530_pfp.fw a530_pfp.fw
check_member lib/firmware/a512_zap.mbn a512_zap.elf
check_member lib/firmware/qcom/LICENSE.qcom.txt LICENSE.qcom
check_member lib/firmware/qcom/NOTICE.qcom.txt NOTICE.qcom
(( $(stat -c %s "$stage/boot.img") <= 64 * 1024 * 1024 )) || { printf 'Image exceeds Tulip boot partition\n' >&2; exit 1; }
chmod 0600 "$stage/boot.img"
ln -T -- "$stage/boot.img" "$out"
sha256sum -- "$out"
