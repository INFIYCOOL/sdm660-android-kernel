# Infinity-X 4.3 ROM as the known-booting Android 17 reference

Verified 19 Dec 2026 against the locally downloaded OTA. This ROM is the
user's known-booting comparison for the SDM636 Tulip family. It is **not**
built from our mainline port; it is stock-4.19 userspace, and it must not be
used to claim any mainline boot success.

## Artifact

- `Project_Infinity-X-4.3-bouquet-07.12.2026-VANILLA-UNOFFICIAL.zip`
- SHA-256: `816fb07a0bbdff7e0fe0699acdbf0e781bb9f812d61e7b63344d0e247268bafe`
- Signed OTA, `ota-type=BLOCK`, target
  `Xiaomi/infinity_bouquet/bouquet:17/CP2A.260605.016/eng.androi:userdebug/release-keys`
- `pre-device=tulip,whyred,twolip,bouquet`; `post-sdk-level=37`;
  `post-security-patch-level=2026-12-01`.
- Dynamic partitions: `system` 1.45 GiB, `product` 2.65 GiB,
  `system_ext` 1.03 GiB, `vendor` 766 MiB, `odm` 1.6 MiB in one
  `qti_dynamic_partitions` group (max 6.2 GiB).

## Boot image

- `boot.img`, 36,372,480 bytes; header v0; OS version 17.0.0 (patch 2026-12);
  cmdline boot devices `soc/c0c4000.sdhci`, `a800000.dwc3`,
  `androidboot.super_partition=system`, `androidboot.verifiedbootstate=green`.
- Decompressed kernel identifies itself:
  `Linux version 4.19.325-cip136-st20-SouthWest-NG-0.23.0` built with Android
  Clang 22.0.2 + LLD 22.0.2 (PGO/BOLT/LTO/MLGO), `#1 SMP PREEMPT`.
- This confirms the known-booting recipe is the **stock 4.19 userspace +
  4.19 kernel**, not a mainline kernel. Comparing it against our port isolates
  kernel-level differences only when we repack the same userspace with our
  `7.3.8-sdm660+` kernel.

## Ramdisk (first stage)

- `fstab.qcom` mounts `system/system_ext/product/vendor/odm` read-only ext4
  logical first-stage; `userdata` is f2fs with
  `fileencryption=aes-256-xts:aes-256-cts:v2+emmc_optimized,quota`; `cache`
  is f2fs+quota; `persist` and `metadata` ext4; modem, bluetooth, dsp
  firmware mounts on `vendor/firmware_mnt`, `vendor/bt_firmware`,
  `vendor/dsp`.
- SELinux is present (vendor_file_contexts, vendor_property_contexts,
  property_contexts, selinuxfs references in `init`).
- The ramdisk contains no explicit keymaster/gatekeeper selection in its
  small set of first-stage files; HAL selection lives in the vendor image.

## Use in this project

- Treat `boot.img` and the vendor HAL set as the "working stock recipe"
  reference for any future same-userspace isolation test: build
  `7.3.8-sdm660+`, pack it into an equivalent boot image, and boot the same
  Infinity-X vendor/system to attribute differences to the kernel.
- Do not repurpose its keymaster/gatekeeper configuration as evidence for our
  default-off QSEECom work; QSEECom stays `CONFIG_TULIP_QSEECOM=n` pending
  the SCM/DMA-BUF listener transport.
