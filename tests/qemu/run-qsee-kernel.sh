#!/usr/bin/env bash
# CI only. Build a separate minimal ARM64 kernel from the pinned port source.
set -euo pipefail
root=$(pwd)
work=$(mktemp -d "$root/qsee-guest.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
bash scripts/prepare-kernel.sh "$work/linux"
cd "$work/linux"
export ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu-
cp "$root"/compat/tulip/qseecom-{abi,buffer,listener}.h "$root/tests/qemu/qsee-kernel.c" drivers/dma-buf/
# Only the accounting helpers enter this guest. The firmware interface and
# platform driver stay disabled in allnoconfig.
sed -n '/^struct qcom_scm_tulip_ops {$/,/^};$/p' include/linux/firmware/qcom/qcom_scm.h > drivers/dma-buf/tulip-accounting.h
sed -n '
    /^struct tulip_resident {$/,/^};$/p
    /^struct tulip_qsee_device {$/,/^};$/p
    /^static struct tulip_resident \*tulip_resident_get(/,/^}$/p
    /^static void tulip_resident_put(/,/^}$/p
' drivers/misc/tulip-qseecom.c >> drivers/dma-buf/tulip-accounting.h
echo 'obj-y += qsee-kernel.o' >> drivers/dma-buf/Makefile
make -s allnoconfig
scripts/config -e ARCH_VIRT -e PRINTK -e TTY -e SERIAL_AMBA_PL011 \
    -e SERIAL_AMBA_PL011_CONSOLE -e SYNC_FILE -e ARM_PSCI_FW -e BUG
make -s olddefconfig
! grep -q '^CONFIG_TULIP_QSEECOM=' .config || exit 1
for opt in DMA_SHARED_BUFFER SERIAL_AMBA_PL011_CONSOLE ARM_PSCI_FW; do
    grep -x "CONFIG_${opt}=y" .config || { echo "missing CONFIG_$opt"; exit 1; }
done
cp .config "$root/qsee-guest.config"
make -s -j"$(nproc)" drivers/dma-buf/qsee-kernel.o
make -s -j"$(nproc)" Image
log="$root/qsee-guest.log"
timeout 90s qemu-system-aarch64 -machine virt -cpu cortex-a53 -m 512M \
    -nographic -no-reboot -kernel arch/arm64/boot/Image \
    -append 'console=ttyAMA0 earlycon=pl011,0x9000000 panic=-1 loglevel=8' | tee "$log"
grep -F 'TULIP-BUFFER: OK' "$log"
grep -F 'TULIP-BUFFER: PASS concurrent resident release and reuse' "$log"
test "$(grep -c 'TULIP-BUFFER: PASS' "$log")" -eq 10
if grep -E 'TULIP-BUFFER: FAIL|BUG:|WARNING:|Kernel panic|Oops:' "$log"; then exit 1; fi
