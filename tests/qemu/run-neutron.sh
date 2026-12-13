#!/usr/bin/env bash
# Use the unmodified phone kernel and capture its console in guest RAM.
set -euo pipefail
artifact=$(realpath "${1:?Neutron artifact directory}")
out=${2:?new output directory}
mkdir "$out"
(cd "$artifact" && sha256sum -c SHA256SUMS)
bash scripts/check-tulip-storage.sh "$artifact/sdm660_android_defconfig.built"
sha256sum "$artifact"/{Image.gz,modules.tar,sdm660_android_defconfig.built} > "$out/inputs.txt"
work=$(mktemp -d "$out/guest.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/rd"
mkdir -p "$work/rd/lib/firmware"
cp android/device/generic/sdm660/tulip/wireless-regdb/{regulatory.db,regulatory.db.p7s,LICENSE} "$work/rd/lib/firmware/"
python3 -I -B scripts/stage-tulip-early-modules.py --qemu-vendor "$artifact" "$work/rd"
count=$(wc -l < "$work"/rd/lib/modules/*/modules.load)
vendor_count=$(wc -l < "$work"/rd/lib/modules/*/modules.vendor)
test "$((count + vendor_count))" -eq "$(wc -w < android/device/generic/sdm660/tulip/modules.all)"
vendor=android/device/generic/sdm660/shared/vendor
qrtr=(-I"$vendor/qrtr/lib" -I"$vendor/qrtr/src" "$vendor"/qrtr/lib/{logging,qrtr,qmi}.c)
daemon=(aarch64-linux-gnu-gcc -static -O1 -pthread -Wall -Wextra -Werror -DANDROID)
"${daemon[@]}" "${qrtr[@]}" "$vendor"/tqftpserv/{tqftpserv,translate}.c -o "$work/rd/tqftpserv"
"${daemon[@]}" "${qrtr[@]}" "$vendor"/rmtfs/{qmi_rmtfs,rmtfs,rproc,sharedmem,storage,util}.c -o "$work/rd/rmtfs"
mkdir -p "$work/rd/data/vendor/tmp/tqftpserv"
python3 -I -B -c 'import sys; sys.stdout.buffer.write(bytes(range(256)) * 4)' > "$work/rd/data/vendor/tmp/tqftpserv/fixture"
mkdir "$work/rd/partitions"
printf 'Tulip test sector' > "$work/rd/partitions/modemst1"
truncate -s 512 "$work/rd/partitions/modemst1"
aarch64-linux-gnu-gcc -static -O1 -pthread -DTULIP_NEUTRON -DTULIP_TEST_FSCRYPT -o "$work/rd/init" \
    "${qrtr[@]}" -I"$vendor/rmtfs" "$vendor/rmtfs/qmi_rmtfs.c" \
    tests/qemu/{init,verity-fec,neutron,fscrypt,qrtr-transfer,snapshot}.c
bash tests/qemu/make-verity-fixture.sh "$work/rd/verity.img"
# The reference loader reads long names from the modem's read-only VFAT mount.
# Populate the guest image with plain text markers only.
mkfs.vfat -C "$work/rd/firmware.img" 8192
mmd -i "$work/rd/firmware.img" ::/image
for name in keymaster.mdt keymaster64.mdt keymaster64.b00; do
    printf 'Tulip fixture %s' "$name" | mcopy -i "$work/rd/firmware.img" - "::/image/$name"
done
mkdir -p "$work/rd/vendor/firmware_mnt"
# No virtio-mmio in the handset kernel. Use loop images in the guest's RAM.
truncate -s 128M "$work/rd/ext4.img" "$work/rd/f2fs.img"
mkfs.ext4 -q -F -b 4096 -O encrypt,stable_inodes "$work/rd/ext4.img"
mkfs.f2fs -f -O encrypt,extra_attr,inode_checksum,compression "$work/rd/f2fs.img"
bash tests/qemu/make-tulip-f2fs.sh "$work/rd"
(cd "$work/rd" && find . -print0 | cpio --null -o -H newc | gzip -1) > "$work/rd.gz"
gzip -dc "$artifact/Image.gz" > "$work/Image"
sha256sum "$work/Image" "$work/rd.gz" >> "$out/inputs.txt"

# The tmpfs root is capped at half of RAM. Leave space for the filesystem
# images, uncompressed drivers, firmware and the verity fixture.
# QEMU virt RAM starts at 0x40000000. Reserve 1 MiB, 32 MiB below the end.
ram_mb=2048
offset_mb=$((ram_mb - 32))
ramoops=$(printf '%x' "$((0x40000000 + offset_mb * 1024 * 1024))")
dtb="$work/virt.dtb"
board=(qemu-system-aarch64 -cpu max -smp 2 -m "${ram_mb}M" -nographic -no-reboot)
"${board[@]}" -machine "virt,dumpdtb=$dtb"
python3 -I -B tests/test-tulip-vendor-dtb.py --guest "$dtb"
node=/reserved-memory/ramoops@$ramoops
fdtput -p -t x "$dtb" /reserved-memory '#address-cells' 2
fdtput -t x "$dtb" /reserved-memory '#size-cells' 2
fdtput "$dtb" /reserved-memory ranges
fdtput -p -t s "$dtb" "$node" compatible ramoops
fdtput -t x "$dtb" "$node" reg 0 "$ramoops" 0 100000
fdtput -t x "$dtb" "$node" console-size 80000
fdtput -t x "$dtb" "$node" record-size 20000
# A guest-only 1 MiB no-map reservation below ramoops. There is no remote VM.
region=$(printf '%x' "$((0x40000000 + (offset_mb - 2) * 1024 * 1024))")
node=/reserved-memory/memory@$region
fdtput -p -t s "$dtb" "$node" compatible qcom,rmtfs-mem
fdtput -t x "$dtb" "$node" reg 0 "$region" 0 100000
fdtput -t x "$dtb" "$node" qcom,client-id 1
fdtput "$dtb" "$node" no-map
rc=0
timeout 240 "${board[@]}" -object "memory-backend-file,id=ram,size=${ram_mb}M,mem-path=$work/ram,share=on" \
    -machine virt,memory-backend=ram -dtb "$dtb" -kernel "$work/Image" -initrd "$work/rd.gz" \
    -append 'panic=-1 loglevel=7 printk.devkmsg=on' || rc=$?
dd if="$work/ram" bs=1M skip="$offset_mb" count=1 status=none | strings -a > "$out/console.log"
tail -45 "$out/console.log"
test "$rc" -eq 0
grep -F 'PASS: initramfs extracted all five full-size storage fixtures' "$out/console.log"
grep -F "Inserted $count early modules on " "$out/console.log"
grep -F "Inserted $vendor_count vendor modules on " "$out/console.log"
grep -F 'PASS: Tulip platform path matches Qualcomm vendor' "$out/console.log"
grep -F 'PASS: Tulip sensor manager, five IIO drivers, registry and PD mapper registered' "$out/console.log"
grep -F 'PASS: QRTR node 1 answered a service lookup' "$out/console.log"
grep -F 'PASS: Tulip tqftpserv published over QRTR and completed a multi-block transfer' "$out/console.log"
grep -F 'PASS: Tulip QRTR upload handles retries, gaps and atomic shorter replacement' "$out/console.log"
grep -F 'PASS: Tulip RMTFS QMI sector round trip kept backing storage read-only' "$out/console.log"
grep -F 'PASS: Tulip system UID reads both Keymaster filenames on read-only VFAT' "$out/console.log"
grep -F 'PASS: system DMA heap allocation, mapping and CPU synchronization' "$out/console.log"
grep -F 'PASS: Tulip QSEECom ABI translates and bounds-checks an ARM64 DMA-BUF window' "$out/console.log"
grep -F 'PASS: Android USB class, FunctionFS ADB/MTP/PTP mounts and gadget ID reuse' "$out/console.log"
grep -F 'PASS: fscrypt v2 emmc_optimized on ext4' "$out/console.log"
grep -F 'PASS: fscrypt v2 emmc_optimized on f2fs' "$out/console.log"
grep -F 'PASS: Tulip encrypted tombstone and ANR writes on RAM snapshot preserve read-only userdata' "$out/console.log"
grep -F 'PASS: Tulip cache F2FS 0x0499 fscrypt remount' "$out/console.log"
grep -F 'PASS: Tulip userdata F2FS 0x1499 Unicode lookup and fscrypt remount' "$out/console.log"
grep -F 'PASS: Tulip read-only probes mount and release ext4 and both F2FS layouts' "$out/console.log"
grep -F 'PASS: Tulip read-only F2FS mounts preserve saved invalid_blkaddr flags' "$out/console.log"
grep -F 'ANDROID-FEATURES: OK (0 failures)' "$out/console.log"
grep -F 'reboot: Power down' "$out/console.log"
if grep -E 'BUG:|WARNING:|Oops|Kernel panic|module verification failed|Unknown symbol|FAIL:|rootfs image is not initramfs|Initramfs unpacking failed|/initrd.image: incomplete write|failed to load regulatory\.db|regulatory\.db is malformed' "$out/console.log"; then
    exit 1
fi
