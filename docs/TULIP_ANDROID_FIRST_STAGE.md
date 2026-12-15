# Tulip Android first-stage boot

This image starts the ARM64 Android 16 (API 36) first-stage init from Google's AOSP SDK, selects the Shenchao device tree, and includes the Tulip GPU firmware. Android init reads the board fstab, mounts system and vendor, switches root, and attempts to execute the installed system's `/system/bin/init selinux_setup`. The diagnostic countdown and its private ADB daemon live in the separate keyed image.

## Build on a PC

Use the `arm64-v8a/ramdisk.img` member of [Google's API 36 revision 2 AOSP SDK archive](https://dl.google.com/android/repository/sys-img/android/arm64-v8a-36_r02.zip). The builder checks the SDK ramdisk and init digests, discards the emulator-specific archive and uses the supplied Neutron artifact's Image.gz and board DTB. Dependencies include bash, bsdtar, lz4, gzip, curl, Python 3, and sha256sum.

```bash
unzip -p arm64-v8a-36_r02.zip arm64-v8a/ramdisk.img > sdk-ramdisk.img
bash scripts/make-tulip-android-image.sh /path/to/kernel-artifacts-neutron sdk-ramdisk.img boot-tulip-retrofit.img retrofit system
# Other virtual test layouts
bash scripts/make-tulip-android-image.sh /path/to/kernel-artifacts-neutron sdk-ramdisk.img boot-tulip-physical.img physical
bash scripts/make-tulip-android-image.sh /path/to/kernel-artifacts-neutron sdk-ramdisk.img boot-tulip-logical.img logical system
bash scripts/make-tulip-android-image.sh /path/to/kernel-artifacts-neutron sdk-ramdisk.img boot-tulip-mixed.img mixed system
```

`physical` mounts system and vendor by GPT name. `logical system` mounts both through device mapper using LP metadata in the physical system partition. `mixed system` mounts logical system and the separate physical vendor filesystem. The generic bring-up fstabs include only first-stage mounts, not `/data` formatting or encryption rules. They are not production verified-boot policies. `TULIP_FSTAB` copies a ROM-supplied fstab without filtering; preserve the installed ROM's AVB settings and any product/system_ext/odm mounts for ROM integration.

For the reported handset, use `retrofit system` for **packaging**. Recovery lists system, system_ext, product, vendor and odm under /dev/block/mapper and marks all five logical. The physical mmcblk0p61 and mmcblk0p62 names still exist. The earlier serial capture showed LP geometry on mmcblk0p61 (system). Device mapper numbers can change, so the fstab names each logical partition. The metadata filesystem on logdump is distinct from LP metadata on system. The supplied recovery output did not include LP extents or actual filesystem signatures. See [recovery findings](../CURRENT_STATUS.md).

When the kernel directory contains the full Neutron artifact, the builder verifies `Image.gz` and `modules.tar` against that build's checksum manifest. It installs the Qualcomm RNG and Novatek touchscreen drivers and their hard dependencies into the ramdisk for Android first-stage module loading. This path also needs `kmod` and `zstd` on the host. The archived `out-73` fixture belongs to 7.3.6 and lacks modules.tar. Keep it separate from 7.3.8 builds. Driver binding and input events need Tulip hardware verification.

The production kernel and DTB are for Tulip. The virtual-disk regression boots physical, fully logical and mixed vendor layouts against a QEMU-configured kernel. A second-stage test executable placed exclusively on the fixture's system partition checks PID 1, the SELinux setup argument, and independent read-only system and vendor mounts before powering off. The test executable is never placed in a phone image.

## Building the five-volume Android 16 product

The Android product uses `TULIP_FSTAB=device/generic/sdm660/tulip/fstab.retrofit-f2fs` in both the product and board configuration. The A-only build uses ordinary dynamic partitions. Android 16 `core/config.mk` supplies `androidboot.super_partition=system` once from `BOARD_SUPER_PARTITION_METADATA_DEVICE`. The layout keeps existing cache and userdata outside the logical partition group and omits blank images for both.

The current single-file super image producer supports one backing device and one group. Check the actual LP block device table, groups and extents before setting the following build variables. Finding LP metadata on `system` alone does not establish which devices hold the extents.

| Variable | Required value from the target layout |
|---|---|
| `TULIP_LP_BLOCK_DEVICES` | `system` if it holds all five volumes |
| `TULIP_LP_SYSTEM_BYTES` | Physical system capacity in decimal bytes |
| `TULIP_LP_GROUP` | Exact group name for system, system_ext, product, vendor and odm |
| `TULIP_LP_GROUP_BYTES` | Group maximum in decimal bytes with room for metadata and alignment |

Multiple backing devices need split image packaging. The physical system and vendor image limits and the synthetic fixture sizes cannot establish target geometry.

For a matching target-files archive and the [v17 prebuilt](https://github.com/INFIYCOOL/sdm660-android-kernel/releases/download/v17-testing/tulip-7.3.8-v17-prebuilt.zip), select the actual panel (`tianma` or `shenchao`) and run both checks.

```bash
python3 -I -B scripts/verify-tulip-retrofit-boot.py "$TARGET_FILES" "$PREBUILT" --panel "$PANEL"
python3 -I -B scripts/check-tulip-staged-modules.py "$TARGET_FILES" "$PREBUILT" \
  --prebuilt-sha256 2234d04f58b1f246faa3e39ee7bd81f4f455be96831ad7809b2150ade24784a4
```

These checks cover the packed boot image, declared image budgets, staged module bytes and Android module indexes. They do not attest the flashed partition layout, bootloader trust or live module loading.

## SDK control with real second-stage init in QEMU

The console report distinguishes the bootstrap, normal and snapshot phases of APEX activation. `APEX_NORMAL_PACKAGE_MOUNTS` counts successful mount messages. `APEX_ACTIVATION_ACKNOWLEDGED` and `KEYSTORE_MODULE_HASH_ACKNOWLEDGED` require separate init observations. For odsign, snapshotde, the vendor module loader and zram modprobe, each `SDK_SERVICE_EXIT` includes the PID, status and whether init logged the matching start. An exit signal or a missing acknowledgement remains visible even when the guest passes the storage check.

For the demo **ROM for the phone**, use the [Tulip Android product and same-image QEMU test](TULIP_DEMO_ROM.md). The SDK path below is only a control, not a ROM for Tulip.

The optional `android_second_stage` input to `bughunt-qemu.yml` runs four mount regressions first, then boots Android's **real system-side init** with its matching vendor and platform policy. The fourth regression uses the product retrofit fstab with disposable system, system_ext, product, vendor and odm partitions and a separate writable logdump partition for metadata. The subsequent SDK control uses an emulator-only fstab and enforcing SELinux.

Use the generic API 36 revision 2 ARM64 SDK archive linked above. [Google's SDK manifest](https://dl.google.com/android/repository/sys-img/android/sys-img2-3.xml) lists 810736863 bytes and SHA-1 `62ad6714df790f89c8a8ad32552ffe20bb16fe87`. Despite its name, `arm64-v8a/system.img` is a **GPT disk**, not an ext4 partition. Its `super` contains `system`, `vendor`, `system_ext`, `product`, and `system_dlkm`. The standalone `vendor.img` is a different GPT disk and is not needed. Do not nest either disk inside a synthetic partition or combine partitions from different Android releases.

With the SDK's `ramdisk.img` and `system.img` in a separate input directory, run from the project root:

```bash
mkdir -p out-qemu/current
cp linux/arch/arm64/boot/{Image.gz,dts/qcom/sdm636-xiaomi-tulip-shenchao.dtb} out-qemu/current/
gzip -dc out-qemu/current/Image.gz | cmp - linux/arch/arm64/boot/Image
TULIP_FSTAB=tests/qemu/fstab.sdk-super bash scripts/make-tulip-android-image.sh \
  out-qemu/current /path/to/arm64-v8a/ramdisk.img out/tulip-qemu-sdk.img logical super
python3 -I -B tests/qemu/android_second_stage.py linux/arch/arm64/boot/Image \
  out/tulip-qemu-sdk.img /path/to/arm64-v8a/system.img out/second-stage-run-1
```

Use a QEMU-configured ARM64 `Image` and a new output directory. The runner reads the GPT and checks the primary Android logical-partition metadata. It inspects the system-as-root init, linker, libc and policy paths without mounting anything on the host. The guest sees the original partitions and file labels through a disposable QCOW2 overlay. Allow additional space for one temporary logical filesystem at a time (about 900 MiB for this SDK) and the overlay. The host needs `sfdisk`, `blkid`, `debugfs` for ext4, `dump.erofs` for EROFS, `qemu-img` and `qemu-system-aarch64`. No writable userdata partition or phone peripherals are supplied.

The QEMU workflow builds the guest Image, its compressed form and the Shenchao DTB from one checkout. It verifies the compressed kernel against the actual guest Image and checks the device tree against the committed DTB. All four ramdisks are packed afresh. QEMU supplies its own virtual hardware tree and does not use the phone's kernel modules. Each workflow run records the inputs in `guest-inputs.txt`. A separate check compares the packed product drivers with the Neutron artifact.

`console.log` records up to ten minutes of guest output for the baseline. The SDK runner uses the Ranchu hardware name only when its init file is present. It keeps the Tulip fstab suffix to select the test ramdisk in the first stage. The physical product path always requires Tulip.

CI saves the original debug kernel and configuration before disabling `DEVTMPFS` for the SDK boot. Android init populates its own tmpfs and processes device events. The `sdk-kernel` checksums bind both versions. The second-stage kernel uses QEMU's PL031 clock as `rtc0`. The separate `sdk_storage` workflow option also applies the Android default-key and fscrypt patches in the disposable kernel tree. It gives Android 90 minutes to initialize fresh 64 MiB metadata and 2 GiB ext4 userdata partitions and requires `user0`. The vendor fstab and vold control encryption. Only logs, configuration and hashes are retained. A mapper mount alone cannot establish which encryption keys were used or whether unlocking works on Tulip.

Android's mount handler needs a partition under `/sys/block/vdc` to identify the root disk. After checking the SDK and vendor hashes, `qemu-io` changes two bytes in the disposable overlay. The Ranchu fstab and the `userdata_block_device` file context both point to `/dev/block/vdc1`. The original disk, precompiled policy and encryption options remain intact.

When vold logs the final `__mount` to logd only, the serial checker follows the ext4 UUID from the read-only `/data` probe through unmount and `encryptFstab`. These steps must use one source throughout, either `vdc1` or `vdc` in earlier captures. It requires the same UUID on a separate writable mapper, its temporary check mount and unmount, its second writable mount, successful late `mount_all`, then `post-fs-data`. A lone filesystem check cannot pass.

The disposable storage guest also supplies two virtconsole ports and `androidboot.logcat=*:V`. Ranchu's `goldfish-logcat` service writes to `/dev/hvc1` when the main service class starts. `logcat.txt` can contain earlier vold messages retained by logd. It can be empty if init stalls before that service starts. The serial console remains the input for the startup checks.

| Required level | Evidence |
|---|---|
| `--require entry` | All expected mounts before second-stage init, a system root switch and no fatal reboot or panic. Diagnostic only. |
| `--require enforcing` (default) | Entry, successful SELinux policy load, observed enforcing mode, no transition back to permissive, positive coldboot acknowledgement and no observed property or AVC denials. |
| `--sdk-storage --require storage` | Enforcing plus a first-stage metadata mount followed by a separate device-mapper userdata mount and `post-fs-data`. |
| `--sdk-storage --require user0` | Storage plus ordered zero exits from `prepareCheckpoint`, `enablefilecrypto`, `earlyBootEnded` and `init_user0` after the mapped mount and `post-fs-data`. A storage command failure, reported Keystore communication error or Keystore termination fails this level. |
| `--require framework` | Enforcing plus service manager readiness, boot completion during the current Zygote lifetime and no detected storage service failure. On the pinned SDK image a PID-matched `vdc checkpoint markBootAttempt` round trip on the current Binder manager can establish readiness. |

`VDC_CHILD_EXIT` reports the process exit status or signal, including retries. Init can log a successful launch while the child is still running. In [the read-only control](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49560993954), `earlyBootEnded` exited zero despite a vold communication error. The `user0` check covers command completion only. It cannot establish hardware-backed key operations or credential unlock. A Binder caller lookup and the APEX activation property are reported separately from `servicemanager.ready` and Zygote startup.

The log checker reports individual observations even when a later requirement fails. A silent or truncated log cannot establish an unobserved milestone. Missing markers may reflect console logging limits. The SDK control covers virtual hardware only.

The host checks run separately with `python3 -I -B tests/qemu/test_android_second_stage.py`. They do not boot Android.

## Retrofit fixture layout

The retrofit fixture uses a GPT disk with one physical partition named `system`. Its LP metadata maps logical `system` (ext4) and `vendor` (EROFS) inside that partition. To reproduce the synthetic metadata with the Android host tools:

```bash
lpmake --device system:54525952 --super-name system --metadata-size 65536 --metadata-slots 1 \
    --partition system:readonly:25165824 --partition vendor:readonly:25165824 \
    --force-full-image --output super.raw
lpdump super.raw
head -c 1048576 super.raw | gzip -n -9 > lp-metadata.gz
```

The standalone Android image includes the product firmware search path `/vendor/firmware/` for direct kernel requests after vendor mounts. The packed GPU firmware is also available to the kernel before the mount. [Measured boot milestones](../handoff/tulip-2026-12-11/kernel-progress.md)
