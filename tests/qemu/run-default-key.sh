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
        -e UNICODE -e FS_VERITY -e QUOTA -e QFMT_V2 \
        -e CRYPTO -e CRYPTO_AES -e CRYPTO_XTS -e CRYPTO_CTS -e KEYS -e DM_DEFAULT_KEY \
        -e VIRTIO_MENU -e VIRTIO_MMIO -e HW_RANDOM -e HW_RANDOM_VIRTIO \
        -e FUTEX -e POSIX_TIMERS -e MULTIUSER -e PROC_FS -e SYSFS
    make -s olddefconfig
    cp .config ../out-key/kernel.config
    for opt in DM_DEFAULT_KEY FS_ENCRYPTION_INLINE_CRYPT BLK_INLINE_ENCRYPTION_FALLBACK \
        BLK_DEV_LOOP CRYPTO_XTS CRYPTO_AES DEVTMPFS TMPFS BINFMT_ELF RD_GZIP \
        SERIAL_AMBA_PL011_CONSOLE ARM_PSCI_FW EXT4_FS F2FS_FS FS_ENCRYPTION \
        UNICODE FS_VERITY QUOTA QUOTA_TREE QFMT_V2 QUOTACTL \
        KEYS CRYPTO_CTS HW_RANDOM_VIRTIO VIRTIO_MMIO; do
        grep -Fx "CONFIG_$opt=y" .config || { echo "missing CONFIG_$opt"; exit 1; }
    done
    make -s -j"$(nproc)" drivers/md/dm-default-key.o fs/crypto/block.o fs/f2fs/data.o
    make -s -j"$(nproc)" Image
)
aarch64-linux-gnu-gcc -static -O2 -Wall -Wextra -Werror -DTULIP_DEFAULT_KEY_INIT \
    tests/qemu/default-key.c tests/qemu/default-key-fscrypt.c \
    tests/qemu/default-key-f2fs.c -o out-key/rd/init
# Empty public fixture only. The guest encrypts it through dm-default-key before mounting.
truncate -s 32M out-key/rd/ext4.img
mkfs.ext4 -q -F -b 4096 -O encrypt,stable_inodes -U 00112233-4455-6677-8899-aabbccddeeff \
    -E lazy_itable_init=0,lazy_journal_init=0 \
    out-key/rd/ext4.img
# F2FS needs segment/checkpoint/NAT/SIT/SSA space; 128 MiB leaves ample free
# segments for a 64 KiB file. F2FS blocks are 4K; mkfs may record 512-byte
# sectors for a regular file even with -w 4096 (both describe 4K blocks).
truncate -s 128M out-key/rd/f2fs.img
mkfs.f2fs -f -t 0 -w 4096 -R 0:0 -C utf8 \
    -O encrypt,extra_attr,project_quota,quota,verity,casefold \
    -U 00112233-4455-6677-8899-aabbccddeeff out-key/rd/f2fs.img
(cd out-key/rd && printf 'init\next4.img\nf2fs.img\n' | cpio -o -H newc | gzip -n > ../initrd.gz)
sha256sum linux/arch/arm64/boot/Image out-key/{kernel.config,initrd.gz} \
    out-key/rd/{ext4,f2fs}.img tests/qemu/default-key{,-fscrypt,-f2fs}.c \
    tests/qemu/default-key-raw.h tests/qemu/verify-default-key-raw.py \
    tests/qemu/default-key-project.h tests/qemu/default-key-verity.h \
    tests/qemu/run-default-key.sh tests/qemu/sdk-{fscrypt,default-key}.patch > out-key/inputs.txt
timeout 360 qemu-system-aarch64 -machine virt -cpu cortex-a53 -m 768M \
    -object rng-random,id=rng0,filename=/dev/urandom -device virtio-rng-device,rng=rng0 \
    -nographic -no-reboot -nic none -kernel linux/arch/arm64/boot/Image \
    -initrd out-key/initrd.gz -append 'console=ttyAMA0 earlycon=pl011,0x9000000 panic=-1' \
    2>&1 | tee out-key/console.log | grep -v -E '^FSCRYPT-(F2FS-)?RAW-BLOCK '
python3 -I -B tests/qemu/verify-default-key-raw.py out-key/console.log
python3 -I -B tests/qemu/verify-default-key-raw.py --filesystem f2fs out-key/console.log
grep -F 'DEFAULT-KEY: PASS' out-key/console.log
grep -F 'DEFAULT-KEY-FSCRYPT: PASS' out-key/console.log
grep -F 'DEFAULT-KEY-F2FS: 0x1499 encrypted Unicode lookup after remount' out-key/console.log
grep -F 'DEFAULT-KEY-F2FS: project quota accounting after remount' out-key/console.log
grep -F 'DEFAULT-KEY-F2FS: encrypted fs-verity SHA-256 and readback after remount' out-key/console.log
grep -F 'DEFAULT-KEY-F2FS: PASS' out-key/console.log
grep -F 'Power down' out-key/console.log
if grep -E 'DEFAULT-KEY(-FSCRYPT|-F2FS)?: FAIL|BUG:|WARNING:|Kernel panic|Oops:' out-key/console.log; then exit 1; fi
