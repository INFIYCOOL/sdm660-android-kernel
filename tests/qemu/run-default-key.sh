#!/usr/bin/env bash
# CI only. No disks are attached to this virtual machine.
set -euo pipefail
mkdir out-key
mkdir out-key/rd
bash scripts/prepare-kernel.sh linux
git -C linux apply --whitespace=error-all ../tests/qemu/sdk-{fscrypt,default-key}.patch
export ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu-
(
    cd linux
    make -s allnoconfig
    scripts/config -e ARCH_VIRT -e PRINTK -e TTY -e SERIAL_AMBA_PL011 \
        -e SERIAL_AMBA_PL011_CONSOLE -e ARM_PSCI_FW -e BUG -e BINFMT_ELF \
        -e BLK_DEV_INITRD -e RD_GZIP -e DEVTMPFS -e SHMEM -e TMPFS \
        -e BLOCK -e BLK_DEV -e BLK_DEV_LOOP --set-val BLK_DEV_LOOP_MIN_COUNT 8 \
        -e MD -e BLK_DEV_DM -e FS_ENCRYPTION -e EXT4_FS -e F2FS_FS \
        -e CRYPTO -e CRYPTO_AES -e CRYPTO_XTS -e DM_DEFAULT_KEY \
        -e FUTEX -e POSIX_TIMERS -e MULTIUSER -e PROC_FS -e SYSFS
    make -s olddefconfig
    cp .config ../out-key/kernel.config
    for opt in DM_DEFAULT_KEY FS_ENCRYPTION_INLINE_CRYPT BLK_INLINE_ENCRYPTION_FALLBACK \
        BLK_DEV_LOOP CRYPTO_XTS CRYPTO_AES DEVTMPFS TMPFS BINFMT_ELF RD_GZIP \
        SERIAL_AMBA_PL011_CONSOLE ARM_PSCI_FW EXT4_FS F2FS_FS; do
        grep -Fx "CONFIG_$opt=y" .config || { echo "missing CONFIG_$opt"; exit 1; }
    done
    make -s -j"$(nproc)" drivers/md/dm-default-key.o fs/crypto/block.o fs/f2fs/data.o
    make -s -j"$(nproc)" Image
)
aarch64-linux-gnu-gcc -static -O2 -Wall -Wextra -Werror -DTULIP_DEFAULT_KEY_INIT \
    tests/qemu/default-key.c -o out-key/rd/init
(cd out-key/rd && printf 'init\n' | cpio -o -H newc | gzip -n > ../initrd.gz)
sha256sum linux/arch/arm64/boot/Image out-key/{kernel.config,initrd.gz} \
    tests/qemu/sdk-{fscrypt,default-key}.patch > out-key/inputs.txt
timeout 120 qemu-system-aarch64 -machine virt -cpu cortex-a53 -m 512M \
    -nographic -no-reboot -nic none -kernel linux/arch/arm64/boot/Image \
    -initrd out-key/initrd.gz -append 'console=ttyAMA0 earlycon=pl011,0x9000000 panic=-1' \
    2>&1 | tee out-key/console.log
grep -F 'DEFAULT-KEY: PASS' out-key/console.log
grep -F 'Power down' out-key/console.log
if grep -E 'DEFAULT-KEY: FAIL|BUG:|WARNING:|Kernel panic|Oops:' out-key/console.log; then exit 1; fi
