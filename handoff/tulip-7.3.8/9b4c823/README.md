# Tulip 9b4c823 · Qualcomm eMMC path diagnostic

[Boot image](boot-tulip-qcom-sdhci.img) · [38 guest checks](qemu-results.txt) · [Capture instructions](../../../docs/GETTING_THE_LOG.md) · [Previous diagnostic](../5fc236c/README.md)

This is a temporary, read-only diagnostic for the Shenchao Redmi Note 6 Pro. It cannot complete normal writable Android startup. It keeps SELinux enforcing under the installed policy, verifies read-only eMMC before Android init and does not include a replacement Keymaster or QSEECom implementation. No handset test of this image has been recorded.

| Item | Identifier |
|---|---|
| Expected serial marker | `kernel+dtb sha256 prefix 48bf90fcbe8faef9` |
| Image SHA-256 | `dfd127508d4187f5d845d0a1b37e42ffa9669781b5b9591c26a4c57827df65a4` |
| Image size | 17,993,728 bytes, boot header v0, page size 4096 |
| Kernel | Linux 7.3.8-sdm660+ from [Neutron run 49014051430](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49014051430), unchanged from 5fc236c |
| Device tree | [Shenchao vendor variant](../../../dtbs/sdm636-xiaomi-tulip-shenchao.qcom.dtb), MSM ID `0x159 0`, board ID `0x40008 0` |

## What failed on the previous image

The owner's serial capture identified the previous image by `65e77b1790dd16b8`. USB reported CONFIGURED. Android loaded 17 modules, mounted metadata and all five logical ext4 volumes, entered second stage at 11.84 seconds, parsed the vendor init scripts and used fstab.qcom. The old symlink satisfied the bootdevice lookup.

At 18.80 seconds SELinux denied fsck.f2fs access to p64. It also denied access to p60 and denied e2fsck access to p53. The target type was the generic `block_device`. Data, cache and persist failed to mount. Starting at 20.21 seconds the log shows a read/write denial on p5 followed by a vendor.qseecomd exit with status 255. The daemon exited 22 times in 125 seconds. The [reference init.target.rc](https://github.com/sundrams-playground/device_xiaomi_bouquet-common/blob/a17/rootdir/etc/init.target.rc#L56-L59) waits for the listeners property at this point. No Zygote start was recorded.

## Changes and verification

[AOSP ueventd](https://android.googlesource.com/platform/system/core/+/refs/heads/android16-release/init/devices.cpp) considers the symlinks it derives from the kernel event when it chooses a device label. A separately created directory symlink does not change that list. The [Linux platform naming code](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/drivers/of/device.c#L283-L311) uses the bus basename and controller address and name.

The vendor-only DTB uses `/soc/sdhci@c0c4000`. The matching boot argument is `androidboot.boot_devices=soc/c0c4000.sdhci`. The ramdisk verifies the actual kernel path and removes the need for the previous forked symlink helper. It checks the read-only state on the disk and p5, p53, p60, p61 and p64. It prints the GPT partition name for p5 when available. It reads no partition payload for this check.

- The DTB conversion round-tripped the original binary and verified the properties of all 449 nodes after adjusting paths and aliases. All 15 fixed memory ranges and the framebuffer passed the memory checks. The standard mainline DTB remains unchanged. DTC warns that the vendor bus name omits the unit address despite its ranges property. Decompilation also reports the existing disabled I2C/SPI duplicate address. Recompiling numeric phandles produces reference warnings. The comparison checks that phandle values and bindings are unchanged.
- [GitHub Actions run 49071636946](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49071636946) booted the same kernel using QEMU virt. A synthetic bus mirrored the naming and address properties from the new DTB. The kernel created the expected platform path. The fixture has no hardware driver and does not emulate the eMMC controller, installed vendor policy or secure world.
- The offline libselinux test used the eMMC rules from the published [Project Infinity-X SDM660 file_contexts](https://github.com/ProjectInfinity-X/device_qcom_sepolicy-legacy-um/blob/1ec10f36855621ca24b6906cae5472f1a5bcc610/legacy/vendor/sdm660/file_contexts) and a generic fallback. The previous path produced the generic type for all 73 names. The new path matched all expected types, including userdata, cache, persist, logdump and SSD. The 73 names include both suffixes for slot patterns. This is a reference policy test. The actual name of p5 and the installed compiled policy are unconfirmed.
- The host and ARM64 launcher tests passed, including wrong-path and read-only failure cases. The 18 Android image and stage tests passed. The final image matched the expected kernel, DTB, boot arguments, AOSP init, fstab and all 17 signed modules in order.

## Repeat the label checks

Run from the repository root with Python 3 and libselinux installed. The comparison loads an isolated text fixture. It does not install or modify SELinux policy.

```sh
mkdir -p out
curl -fsSL https://raw.githubusercontent.com/ProjectInfinity-X/device_qcom_sepolicy-legacy-um/1ec10f36855621ca24b6906cae5472f1a5bcc610/legacy/vendor/sdm660/file_contexts -o out/infinity-sdm660-file_contexts
python3 -I -B tests/test-tulip-block-labels.py out/infinity-sdm660-file_contexts
python3 -I -B tests/test-tulip-vendor-dtb.py
python3 -I -B tests/test-tulip-memory.py
bash tests/tulip-early-log/test.sh
```

## Remaining work

Check the next owner-provided capture for the hash, native eMMC path, p5 name, read-only guard and block types. If access changes to a read-only failure, that is consistent with the guard. A mount error in this diagnostic is insufficient evidence of corruption. Keep the protection in place. Do not format partitions.

The earlier handset log found QSEECom firmware and skipped the machine. The prior launcher also reported no /dev/qseecom before Android init. The [4.19 driver](https://github.com/INFIYCOOL/android_kernel_xiaomi_sdm660_419/blob/back-susfs-bakasu-test/drivers/misc/qseecom.c) provides a vendor ABI that [mainline QSEECom](https://github.com/gregkh/linux/blob/v7.3.8/drivers/firmware/qcom/qcom_qseecom.c) lacks. Confirm the HAL architecture, listener ABI, shared-memory allocator and trusted firmware before attempting integration. A block label fix cannot supply that interface or prove Keymaster availability.

The kernel CRNG initialized, but Android prng_seeder received ENODEV. The [Qualcomm driver](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/drivers/char/hw_random/qcom-rng.c) does not register the SDM660 PRNG-EE as a true hardware RNG. The firmware TRNG module loaded without a confirmed source. No entropy claims or random-device substitutions were added.
