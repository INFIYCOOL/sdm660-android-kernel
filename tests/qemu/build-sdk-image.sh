#!/usr/bin/env bash
# Run after the debug kernel's storage and first-stage tests. The in-tree
# build ends in SDK configuration. Boot the SDK with OUTPUT/Image.
set -euo pipefail

fail() {
    echo "build-sdk-image: $*" >&2
    exit 1
}

[[ $# == 2 && -n $1 && -n $2 ]] || fail "usage: $0 KERNEL_DIRECTORY OUTPUT_DIRECTORY"
kernel=$(realpath -e -- "$1")
output=$(realpath -m -- "$2")
image=arch/arm64/boot/Image
[[ -s $kernel/.config && -s $kernel/$image && -x $kernel/scripts/config ]] ||
    fail "expected an in-tree ARM64 debug build in $kernel"
[[ $output != "$kernel" && $output != "$kernel"/* ]] || fail "use an output directory outside the kernel tree"
mkdir -p -- "$output"
for file in Image.debug config.debug Image config SHA256SUMS; do
    [[ ! -e $output/$file && ! -L $output/$file ]] || fail "refusing to overwrite $output/$file"
done

export ARCH=arm64 CROSS_COMPILE=${CROSS_COMPILE:-aarch64-linux-gnu-}
unset KBUILD_OUTPUT KCONFIG_CONFIG
cd "$kernel"
grep -Fxq CONFIG_DEVTMPFS=y .config || fail "debug kernel must have CONFIG_DEVTMPFS=y"
for option in ARM64 KASAN PROVE_LOCKING DEBUG_ATOMIC_SLEEP UBSAN BOOT_CONFIG \
              BLK_DEV_INITRD RD_GZIP TMPFS TMPFS_XATTR SYSFS SERIAL_AMBA_PL011_CONSOLE \
              VIRTIO VIRTIO_MMIO VIRTIO_BLK SCSI_VIRTIO BLK_DEV_SD HW_RANDOM_VIRTIO \
              BLK_DEV_LOOP BLK_DEV_DM EXT4_FS EROFS_FS F2FS_FS F2FS_FS_COMPRESSION \
              FS_ENCRYPTION FS_ENCRYPTION_INLINE_CRYPT DM_CRYPT DM_VERITY DM_VERITY_FEC \
              AUDIT SECURITY_SELINUX SECURITYFS CRYPTO_LIB_SHA256; do
    grep -Fxq "CONFIG_$option=y" .config || fail "missing CONFIG_$option=y in debug kernel"
done
grep -Eq '^CONFIG_LSM="([^",]+,)*selinux(,[^",]+)*"$' .config || fail "SELinux missing from CONFIG_LSM"

# Keep independent copies even if olddefconfig or the incremental build fails.
cp -- "$image" "$output/Image.debug"
cp -- .config "$output/config.debug"
cmp "$image" "$output/Image.debug"
cmp .config "$output/config.debug"
debug_hashes=$(cd "$output" && sha256sum Image.debug config.debug)
printf '%s\n' "$debug_hashes"

# Automount alone does not stop the kdevtmpfs worker. Android creates its
# own nodes on tmpfs. Only the parent and its dependent options may change.
scripts/config --disable DEVTMPFS
make olddefconfig
grep -Fxq '# CONFIG_DEVTMPFS is not set' .config || fail "olddefconfig did not disable devtmpfs"
if grep -Eq '^CONFIG_DEVTMPFS(_MOUNT|_SAFE)?=' .config; then
    fail "devtmpfs option still enabled"
fi
config_without_devtmpfs() {
    sed -E '/^(# )?CONFIG_DEVTMPFS(_MOUNT|_SAFE)?(=| is not set$)/d' "$1"
}
diff -u <(config_without_devtmpfs "$output/config.debug") <(config_without_devtmpfs .config) ||
    fail "unexpected configuration change outside devtmpfs"
cp -- .config "$output/config"
make -j"$(nproc)" Image
cmp .config "$output/config" || fail "configuration changed during build"
[[ -s $image ]] || fail "SDK Image missing or empty"
if cmp -s "$image" "$output/Image.debug"; then
    fail "SDK Image is identical to the debug Image"
fi
cp -- "$image" "$output/Image"
cmp "$image" "$output/Image"
cd "$output"
printf '%s\n' "$debug_hashes" | sha256sum --check --strict -
sha256sum Image.debug config.debug Image config > SHA256SUMS
sha256sum --check --strict SHA256SUMS
cat SHA256SUMS
