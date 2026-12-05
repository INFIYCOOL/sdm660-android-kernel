# Tulip Android first-stage boot

This image starts the ARM64 Android 16 (API 36) first-stage init from Google's AOSP SDK, selects the Shenchao device tree, and includes the Tulip GPU firmware. Android init reads the board fstab, mounts system and vendor, switches root, and attempts to execute the installed system's `/system/bin/init selinux_setup`. The diagnostic countdown and its private ADB daemon live in the separate keyed image.

## Build on a PC

Use the `arm64-v8a/ramdisk.img` member of [Google's API 36 revision 2 AOSP SDK archive](https://dl.google.com/android/repository/sys-img/android/arm64-v8a-36_r02.zip). The builder checks the SDK ramdisk and init digests, discards the emulator-specific archive and uses the supplied Neutron artifact's Image.gz and board DTB. Dependencies include bash, bsdtar, lz4, gzip, curl, Python 3, and sha256sum.

```bash
unzip -p arm64-v8a-36_r02.zip arm64-v8a/ramdisk.img > sdk-ramdisk.img
bash scripts/make-tulip-android-image.sh out-73 sdk-ramdisk.img boot-tulip-physical.img physical
bash scripts/make-tulip-android-image.sh out-73 sdk-ramdisk.img boot-tulip-logical.img logical system
```

Use the physical image when system and vendor have filesystem signatures. Use the second image when system holds Android LP geometry and backs retrofit logical partitions. The builder accepts a different metadata partition name for other layouts, and `TULIP_FSTAB` can supply the installation's matching mount and verification configuration. GPT labels alone cannot distinguish these layouts. The keyed diagnostic logs filesystem signatures and can be used to identify the layout.

The production kernel and DTB are for Tulip. The virtual-disk test boots both layouts against a QEMU-configured kernel. A second-stage test executable placed exclusively on the fixture's system partition checks PID 1, the SELinux setup argument, and independent read-only system and vendor mounts before powering off. The test executable is never placed in a phone image.

The retrofit fixture uses a GPT disk with one physical partition named `system`. Its LP metadata maps logical `system` (ext4) and `vendor` (EROFS) inside that partition. To reproduce the synthetic metadata with the Android host tools:

```bash
lpmake --device system:54525952 --super-name system --metadata-size 65536 --metadata-slots 1 \
    --partition system:readonly:25165824 --partition vendor:readonly:25165824 \
    --force-full-image --output super.raw
lpdump super.raw
head -c 1048576 super.raw | gzip -n -9 > lp-metadata.gz
```
