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

## SDK control: real second-stage init in QEMU

For the demo **ROM for the phone**, use the [Tulip Android product and same-image QEMU test](TULIP_DEMO_ROM.md). The SDK path below is only a control, not a ROM for Tulip.

The optional `android_second_stage` input to `bughunt-qemu.yml` runs the three mount regressions first, then boots Android's **real system-side init** with its matching vendor and platform policy. This uses an emulator-only fstab, not a change to either handset image. SELinux is not set permissive.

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

`console.log` records up to ten minutes of guest output. The SDK runner uses the Ranchu hardware name only when its init file is present. It keeps the Tulip fstab suffix to select the test ramdisk in the first stage. The physical product path always requires Tulip.

| Required level | Evidence |
|---|---|
| `--require entry` | All expected mounts before second-stage init, a system root switch and no fatal reboot or panic. Diagnostic only. |
| `--require enforcing` (default) | Entry, successful SELinux policy load, observed enforcing mode, no transition back to permissive, positive coldboot acknowledgement and no observed property or AVC denials. |
| `--require framework` | All preceding evidence plus service manager readiness, a zygote PID and the boot-completed property. |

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

## SDK second-stage control: current limits (2026-12-18, CI run 50379348390)

Re-run of the SDK control on mainline-android-port @ 16169e7 passed all first-stage
mounts and reached second-stage init with enforcing SELinux, then failed the
`--require enforcing` gate. The failure is inherent to the SDK emulator image,
not a kernel bug:

- **dlkm ABI mismatch (expected).** Every vendor module (`virtio_input.ko`,
  `failover.ko`, `nd_virtio.ko`, `virtio_snd.ko`, `virtual_cpufreq.ko`) fails
  insmod with `module *.ko: .gnu.linkonce.this_module section size must match
  the kernel's built struct module size`. `dlkm_loader` then aborts
  (`Check failed: m.LoadListedModules(false)`). The SDK `system_dlkm/vendor`
  modules are built for the stock emulator (GKI) kernel, so they cannot load
  against the mainline `.config`; the module tree under `system_dlkm` is
  expected to come from the matched build (SDK control uses `logical super`
  with the SDK's own `system_dlkm`, which is foreign).
- **Property-service AVC denials (expected for this control).** The SDK
  guest policy denies `init` property sets in enforcing mode (`ro.gsid.image_running`,
  `init.svc.*`, `init.svc_debug_pid.*`, `vendor_default_prop`,
  `init_service_status_private_prop`). `wait_for_coldboot_done` never
  acknowledged, so servicemanager/zygote never start and the gate yields
  `COLDBOOT_ACKNOWLEDGED=0`.

The framework (`--require framework`) and "no AVC denials" gates cannot pass
with the stock emulator system/vendor image on this kernel; those gates are
valid only against a product-built vendor with matched kernel modules and
product policy. This is documented as a control limitation, not a product claim.
