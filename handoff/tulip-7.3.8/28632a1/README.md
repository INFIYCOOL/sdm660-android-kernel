# Tulip 28632a1 · Shenchao ERM diagnostic

[Boot image](boot-tulip-qcom-erm.img) · [Checksums](SHA256SUMS) · [Serial capture](../../../docs/GETTING_THE_LOG.md) · [Guest results](qemu-results.txt)

This temporary boot image keeps eMMC read-only and requires the Shenchao panel and the observed Tulip partition layout. It cannot validate normal writable Android startup. No handset boot of this image has been recorded.

| Check | Expected value |
|---|---|
| Serial marker | `kernel+dtb sha256 prefix 6fcba7d3abd4e93a` |
| Boot image | 17,993,728 bytes, header v0, 4096-byte pages |
| SHA-256 | `05a904dc7a086baca7ceb194403610c3bfe9de4745d1a09c5e0fa136d8f71d90` |
| Board | MSM ID `0x159 0`, board ID `0x40008 0` |
| Kernel | Linux 7.3.8-sdm660+ from [Neutron run 49014051430](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49014051430) |

## Changes

[Patch 0017](../../../patches/0017-arm64-dts-qcom-tulip-erm-haptics.patch) selects the rotating mass motor and square waveform from [Xiaomi's 4.19 Tulip board configuration](https://github.com/INFIYCOOL/android_kernel_xiaomi_sdm660_419/blob/889ecda6e9bd0ba709ef31521b9715602dbaa9c2/arch/arm64/boot/dts/vendor/qcom/xiaomi/longcheer/tulip/tulip-base.dtsi#L22-L25). The previous board definition inherited the PMIC's linear actuator setting. Both panel variants now select ERM. The compressed kernel and 17 early modules are unchanged.

The image retains the [9b4c823 SDHCI change](../9b4c823/README.md). Android should see `soc/c0c4000.sdhci` during device creation so it can match the vendor partition labels. Both versions still await physical confirmation. The [firmware staging changes](../../../docs/FIRMWARE.md) apply to a separately prepared vendor tree. No new stock firmware was packed in this image.

## Verification

* [GCC and sparse](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49073349907) built matching native Tulip DTBs. The patch style report flagged a missing developer sign-off and the reference format. The reference now uses Link. A developer sign-off is still needed for upstream submission.
* [Neutron guest run](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49073104528) passed 43 checks using a virtual board and test init. All 17 early and 65 vendor modules loaded, and Wi-Fi, Bluetooth, audio and video classes registered. The guest uses synthetic hardware and did not boot this phone image.
* Offline checks verified the exact appended Shenchao DTB, signed modules and load order, AOSP init, retrofit fstab, command line and storage guard. Native and ARM64 launcher tests, 18 Android fixture tests and the reference policy lookup for 73 partition names on each platform path passed.

## Next evidence

The [last phone capture](../9b4c823/README.md#what-failed-on-the-previous-image) used 5fc236c. Android reached second-stage init and mounted six volumes. SELinux denied access to generic block devices and the QSEECom service exited 22 times. Touch and vibrator drivers registered. Input events and motor motion remain untested.

1. Match the serial marker, then check for `native eMMC path verified`, `eMMC read-only verified` and the reported GPT name for partition 5. Keep the guard in place.
2. Compare the SELinux target types for partitions 5, 53, 60 and 64. Separate denied access to generic block devices from expected read-only mount failures.
3. Check for a real QSEECom device, listener readiness, Keymaster and Zygote. The vendor listener ABI, trusted applications and secure memory handling need verification before encrypted userdata can work. The mainline firmware interface alone does not implement the 4.19 vendor ABI.
4. Check whether the hardware RNG still reports ENODEV. The kernel CRNG initialized on the last boot. The hardware entropy source remains unresolved.
