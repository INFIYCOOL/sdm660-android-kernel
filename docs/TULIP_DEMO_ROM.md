# Tulip demo ROM and emulator check

The active Android 17 target is [LineageOS 24 `lineage_tulip`](LINEAGEOS_24_PORT.md).
The Android 16 checks below are historical controls; they do not validate a
LineageOS 24 build.

The demo is an Android product for the **Redmi Note 6 Pro** (`PRODUCT_DEVICE=tulip`), not Google's emulator ROM. `tulip_demo-userdebug` inherits this port's Tulip vendor services, HALs, policy and mainline kernel module list. Its default device tree is Shenchao, matching the bootloader selection in the handoff; `TULIP_PANEL=tianma` selects the other variant. The demo does not request permissive SELinux and enables the Android framework/vendor and kernel VINTF checks. The original bring-up product is separate.

This profile targets the documented physical, A-only layout: a 64 MiB boot partition, a 3 GiB ext4 system partition and a 2 GiB ext4 vendor partition. It is **not** a retrofit installer or proof of what is installed on a particular phone. Do not use an SDK `super` disk, an emulator vendor, or a vendor image from a different build. No handset boot, hardware support, or completed Android framework boot is claimed.

## Build on an authorized Android build host

Both Tulip products require kernel VINTF checks. Use the [v18 kernel inputs](RELEASE-NOTES-v18-testing.md) or a compatible later build. The Tulip framework matrix adds local Linux 7.3 requirements through `DEVICE_FRAMEWORK_COMPATIBILITY_MATRIX_FILE`. Android 16 r1's stock kernel families stop at 6.12. The port keeps the actual `7.3.8-sdm660+` release and checks the configuration. A host test using Android 16 r1 `libvintf` at trial level 6 accepted the v18 kernel and rejected each of 66 altered settings, version 7.3.7 and two other kernel families.

The [tracefs patch](../android/patches/0001-init-write-existing-tracefs-controls.patch) now targets the pinned LineageOS 24 `system/core` snapshot: init should open existing kernel tracing controls without requesting file creation. Its host fixture confirms missing controls still fail, ordinary files retain creation, and symlinks stay rejected. The patch has not been exercised in a booted Android image. The saved Ranchu SDK run also denied init access to a generic sysfs `discard_max_bytes` attribute; that SDK policy denial is not resolved by this tracefs patch.

The kernel check alone cannot establish framework compatibility. Android 16 r1 has no level 4 framework matrix for the current shared manifest. The product also needs a complete set of compatible HALs. Run `check_target_files_vintf` against the assembled target files before treating any build as compatible.

Use an adequately provisioned Android source tree with this device tree's mainline userspace dependencies, including the Mesa and graphics HAL modules referenced in `shared/device.mk`. Before Soong scans the tree, follow [the Tulip Mesa preparation steps](../android/device/generic/sdm660/tulip/mesa/README.md) to verify and stage the pinned Linaro 20250311 Mesa package. An SDK install or this kernel checkout alone is not an Android build tree. Place `android/device/generic/sdm660` at `device/generic/sdm660` in that tree. Stage the **complete matching** kernel artifact with this repo's `scripts/fetch-prebuilt-kernel.sh` (use the extracted 7.3.8 Neutron artifact for the current IPA and RMNET payload); the local `out-73` subset alone lacks `modules.tar`. Stage only firmware you are authorized to use. Do not add private keys or proprietary blobs to the source review.

In the Android build tree:

```bash
source build/envsetup.sh
lunch tulip_demo-userdebug
m target-files-package check_target_files_vintf
```

Use the resulting **single target-files ZIP**, containing `IMAGES/boot.img`, `IMAGES/system.img` and `IMAGES/vendor.img`. It is a build artifact, not an installer. Never mix images from different builds. An unresolved module, policy or VINTF error is a bring-up blocker; don't disable the check to get a green build.

## Test that same product, without a phone

From the port checkout, with the matching Android host tools on `PATH`:

```bash
python3 -I -B tests/qemu/tulip_demo.py /path/to/tulip_demo-target_files.zip out/tulip-demo-run-1 \
  --prebuilts /path/to/kernel-artifacts-neutron --qemu-kernel /path/to/qemu-debug/arch/arm64/boot/Image
```

Omit `--qemu-kernel` for package checks only. Use a fresh output directory. The checker requires actual Tulip vendor properties and fstab, enabled VINTF and kernel metadata, correct image size limits, and a boot image matching the selected port kernel and panel DTB. It reads the ext4 images without mounting them and checks their build properties against the same target-files metadata. Pass the complete matching 7.3.8 CI artifact via `--prebuilts`. Use `--panel tianma` only for a matching build. The AOSP `check_target_files_vintf` tool must pass. The checker records the hashes of the original three image members in `source-image-sha256.txt`.

For QEMU it extracts the **same boot ramdisk** and places the original system/vendor filesystem bytes (expanded if Android sparse) on a temporary disk. No files are installed into Android and no emulator HALs are substituted. Only the kernel, virtual devices, console and boot-disk discovery differ. The first-stage mounts and real second-stage init entry are checked in `guest/console.log`. This early-boot test does not validate Xiaomi LK or the phone's verified-boot chain, model writable userdata, or test the GPU/display or radios. Google's [API 36 SDK test](TULIP_ANDROID_FIRST_STAGE.md) remains an independent control; passing it does not validate the Tulip ROM.

## Kernel module acceptance

The product checker expects a regular executable or a resolved in-image symlink at `/system/bin/modprobe`. Android 16 [toolbox](https://android.googlesource.com/platform/system/core/+/refs/heads/android16-release/toolbox/Android.bp) installs that symlink. The checker verifies the vendor init command, both module lists and the dependencies against the source archive. It compares every selected .ko byte for byte with the decompressed kernel artifact and checks the vermagic release. The three early objects are checked again inside boot.img. The demo uses the unversioned AOSP module directory. The separately packaged bring-up images use a versioned directory.

These checks require the product image, libarchive tools, debugfs, zstd and the artifact's SHA256SUMS, modules.tar, Image.gz and panel DTB. They cannot establish that a driver bound to real hardware. Preserve the output of the actual target-files checks separately from synthetic fixture results.

## GitHub usage

The repository's hosted QEMU workflow is manually dispatched, read-only, time-limited, and uploads only short-lived test logs and hashes. It does not build or publish the full ROM. Do full Android builds on an authorized builder with sufficient disk, memory and budget; do not spread builds across runs or accounts to bypass quotas. Review logs and redistribution rights before sharing artifacts. Follow [GitHub's Actions terms](https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features#actions), [acceptable-use policies](https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies), and the [current Actions limits](https://docs.github.com/en/actions/reference/limits).
