#!/usr/bin/env bash
# Test the actual Tulip physical-layout ramdisk on a virtual GPT disk.
set -euo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
kernel=$(realpath "${1:?QEMU-capable ARM64 kernel Image}")
img=$(realpath "${2:?Tulip first-stage boot.img}")
out=$(realpath -m "${3:?new test output directory}")
mkdir -p "$out"
work=$(mktemp -d "$out/fixture.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
python3 - "$img" "$work/ramdisk.gz" <<'PY'
import struct, sys
from pathlib import Path
data = Path(sys.argv[1]).read_bytes()
assert data[:8] == b'ANDROID!'
ksize, _, rsize, _, _, _, _, page = struct.unpack_from('<8I', data, 8)
start = page + ((ksize + page - 1) // page) * page
Path(sys.argv[2]).write_bytes(data[start:start+rsize])
PY
mkdir -p "$work/system"/{dev,sys,proc,mnt,metadata,debug_ramdisk,second_stage_resources,vendor,system/bin} "$work/vendor"
touch "$work/vendor/qemu-vendor-marker"
"${CC:-aarch64-linux-gnu-gcc}" -static -Os -o "$work/system/system/bin/init" "$repo/tests/qemu/first-stage-handoff.c"
for part in system vendor; do
    truncate -s 24M "$work/$part.ext4"
    mkfs.ext4 -q -F -d "$work/$part" "$work/$part.ext4"
done
truncate -s 52M "$work/disk.img"
uuid=01020304-0506-0708-090a-0b0c0d0e0f10
sfdisk "$work/disk.img" <<TABLE
label: gpt
unit: sectors

start=2048, size=49152, name=system, uuid=$uuid
start=51200, size=49152, name=vendor
TABLE
dd if="$work/system.ext4" of="$work/disk.img" bs=1M seek=1 conv=notrunc status=none
dd if="$work/vendor.ext4" of="$work/disk.img" bs=1M seek=25 conv=notrunc status=none
log="$out/android-first-stage.log"
status=0
# Android 16 classifies a UUID-selected boot disk by its MMC, NVMe or SCSI
# ancestor. Give the test disk a SCSI ancestor so init creates by-name links.
timeout 240 qemu-system-aarch64 -M virt -cpu max -smp 2 -m 1536M -nographic -no-reboot \
    -kernel "$kernel" -initrd "$work/ramdisk.gz" -nic none \
    -drive "file=$work/disk.img,format=raw,if=none,id=system,snapshot=on" \
    -device virtio-scsi-device,id=scsi0 -device scsi-hd,drive=system,bus=scsi0.0 \
    -append "console=ttyAMA0 earlycon=pl011,0x9000000 panic=-1 loglevel=7 rdinit=/init androidboot.hardware=tulip androidboot.boot_part_uuid=$uuid" \
    > "$log" 2>&1 || status=$?
tail -40 "$log"
test "$status" = 0
grep -Fq 'ANDROID FIRST STAGE HANDOFF PASS' "$log"
grep -Fq 'reboot: Power down' "$log"
