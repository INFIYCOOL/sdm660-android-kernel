#!/usr/bin/env bash
# Test the actual Tulip Android ramdisk on a virtual GPT disk.
set -euo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
kernel=$(realpath "${1:?QEMU-capable ARM64 kernel Image}")
img=$(realpath "${2:?Tulip first-stage boot.img}")
out=$(realpath -m "${3:?new test output directory}")
layout=${4:-physical}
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
flags=()
size=24M
if [[ $layout == five ]]; then
    flags+=(-DTULIP_FIVE)
    size=8M
    mkdir -p "$work/system"/{system_ext,product,odm}
    touch "$work/system/qemu-system-marker"
fi
"${CC:-aarch64-linux-gnu-gcc}" -static -Os "${flags[@]}" -o "$work/system/system/bin/init" "$repo/tests/qemu/first-stage-handoff.c"
truncate -s "$size" "$work/system.ext4"
mkfs.ext4 -q -F -d "$work/system" "$work/system.ext4"
uuid=01020304-0506-0708-090a-0b0c0d0e0f10
boot_args="androidboot.hardware=tulip androidboot.boot_part_uuid=$uuid"
case "$layout" in
    five)
        # Disposable 64 MiB system and 8 MiB logdump. No cache or userdata.
        truncate -s 74M "$work/disk.img"
        sfdisk "$work/disk.img" <<TABLE
label: gpt
unit: sectors

start=2048, size=131072, name=system, uuid=$uuid
start=133120, size=16384, name=logdump
TABLE
        # lpmake --metadata-size 65536 --metadata-slots 2 --super-name system
        # --device system:67108864 --group test_lp:50331648 --force-full-image
        # with five 8 MiB readonly members in the order below. Keep the first
        # 12288 + 4*65536 bytes. The first extent begins at 1 MiB within system.
        gzip -dc "$repo/tests/qemu/lp-metadata-five.gz" | dd of="$work/disk.img" bs=1M seek=1 conv=notrunc status=none
        system_offset=2; vendor_offset=26
        for entry in system_ext:10 product:18 odm:34 metadata:65; do
            name=${entry%:*}
            mkdir -p "$work/$name"
            touch "$work/$name/qemu-$name-marker"
            mkfs.ext4 -q -F -d "$work/$name" "$work/$name.ext4" 8M
            dd if="$work/$name.ext4" of="$work/disk.img" bs=1M seek="${entry#*:}" conv=notrunc status=none
        done
        mkfs.ext4 -q -F -d "$work/vendor" "$work/vendor.fs" 8M
        # This guest has one transport. Use its platform path just as the
        # Tulip product selects the eMMC controller on the handset.
        boot_args="androidboot.hardware=tulip androidboot.boot_devices=a003e00.virtio_mmio androidboot.super_partition=system" ;;
    physical)
        truncate -s 24M "$work/vendor.fs"
        mkfs.ext4 -q -F -d "$work/vendor" "$work/vendor.fs"
        truncate -s 52M "$work/disk.img"
        sfdisk "$work/disk.img" <<TABLE
label: gpt
unit: sectors

start=2048, size=49152, name=system, uuid=$uuid
start=51200, size=49152, name=vendor
TABLE
        system_offset=1; vendor_offset=25 ;;
    logical-system)
        mkfs.erofs "$work/vendor.fs" "$work/vendor"
        truncate -s 56M "$work/disk.img"
        sfdisk "$work/disk.img" <<TABLE
label: gpt
unit: sectors

start=2048, size=106496, name=system, uuid=$uuid
TABLE
        # LP geometry and two read-only linear extents inside GPT's system.
        gzip -dc "$repo/tests/qemu/lp-metadata.gz" | dd of="$work/disk.img" bs=1M seek=1 conv=notrunc status=none
        system_offset=2; vendor_offset=26
        boot_args+=" androidboot.super_partition=system" ;;
    mixed)
        truncate -s 24M "$work/vendor.fs"
        mkfs.ext4 -q -F -d "$work/vendor" "$work/vendor.fs"
        truncate -s 52M "$work/disk.img"
        sfdisk "$work/disk.img" <<TABLE
label: gpt
unit: sectors

start=2048, size=53248, name=system, uuid=$uuid
start=55296, size=49152, name=vendor
TABLE
        gzip -dc "$repo/tests/qemu/lp-metadata-mixed.gz" | dd of="$work/disk.img" bs=1M seek=1 conv=notrunc status=none
        system_offset=2; vendor_offset=27
        boot_args+=" androidboot.super_partition=system" ;;
    *) echo "Unknown test layout: $layout" >&2; exit 2 ;;
esac
dd if="$work/system.ext4" of="$work/disk.img" bs=1M seek="$system_offset" conv=notrunc status=none
dd if="$work/vendor.fs" of="$work/disk.img" bs=1M seek="$vendor_offset" conv=notrunc status=none
log="$out/android-first-stage.log"
status=0
# Android 16 classifies a UUID-selected boot disk by its MMC, NVMe or SCSI
# ancestor. Give the test disk a SCSI ancestor so init creates by-name links.
timeout 240 qemu-system-aarch64 -M virt -cpu max -smp 2 -m 1536M -nographic -no-reboot \
    -kernel "$kernel" -initrd "$work/ramdisk.gz" -nic none \
    -drive "file=$work/disk.img,format=raw,if=none,id=system,snapshot=on" \
    -device virtio-scsi-device,id=scsi0 -device scsi-hd,drive=system,bus=scsi0.0 \
    -append "console=ttyAMA0 earlycon=pl011,0x9000000 panic=-1 loglevel=7 printk.devkmsg=on $boot_args" \
    > "$log" 2>&1 || status=$?
tail -40 "$log"
test "$status" = 0
grep -Fq 'ANDROID FIRST STAGE HANDOFF PASS' "$log"
grep -Fq 'reboot: Power down' "$log"
if [[ $layout == five ]]; then
    grep -Fq 'ANDROID FIVE VOLUME HANDOFF PASS' "$log"
    awk '/__mount\(source=\/dev\/block\/by-name\/logdump,target=\/metadata,type=ext4\)=0:/ { mounted=1 }
         /Created logical partition / { if (!mounted) bad=1; count++ }
         END { exit (bad || count != 5) }' "$log"
fi
if [[ $layout == mixed ]]; then
    grep -Fq 'Created logical partition system on device /dev/block/dm-0' "$log"
    grep -Fq '__mount(source=/dev/block/dm-0,target=/system,type=ext4)=0:' "$log"
    grep -Fq '__mount(source=/dev/block/by-name/vendor,target=/vendor,type=ext4)=0:' "$log"
fi
