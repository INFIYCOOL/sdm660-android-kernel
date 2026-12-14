# Tulip storage gaps at `cba306f`

**The physical demo fstab is incompatible with the documented retrofit.** The read-only diagnostic mounted five logical ext4 volumes and `/metadata`. Writable boot, storage health and encrypted data access remain unverified.

| Tulip input | First stage | Later storage |
|---|---|---|
| Default `tulip_demo` · `fstab.ramdisk` | Physical system and vendor by GPT name, EROFS or ext4 | Ext4 `/data` with `formattable` and FBE v2. No cache, metadata or persist entry. |
| Opt-in product · `fstab.retrofit-f2fs` | Logical system, system_ext, product, vendor and odm by name, ext4 read-only. Physical logdump backs ext4 `/metadata` without `ro`. | F2FS cache and late-mounted F2FS userdata. FBE `aes-256-xts:aes-256-cts:v2+emmc_optimized`, quota, no `formattable`. No persist entry. |
| Serial diagnostic · `fstab.retrofit` | Same five logical names with EROFS fallback. Logdump mounts `ro,noload`. | This ramdisk fstab omits userdata, cache and persist. The launcher keeps eMMC read-only even if vendor init attempts further mounts. |

## Evidence needed from the matching build

- **Layout and selection.** Compare the actual boot ramdisk, command line or bootconfig, vendor and ODM fstabs, and LP partition metadata. `TULIP_FSTAB` must reach product and board configuration. Both product profiles copy their input to `root/fstab.tulip` and `vendor/etc/fstab.tulip`. Only the retrofit selection adds `androidboot.super_partition=system`. LP geometry was seen on physical system. Confirm backing extents and partition groups. Physical vendor alone cannot substitute for logical vendor. The demo checker rejects dynamic layouts.
- **Encryption and metadata.** Confirm the deployed fscrypt policy, F2FS features and vold mount timing. Verify whether metadata encryption requires `metadata_encryption` or `keydirectory` and the actual key location. Neither product fstab specifies these options. Mounting logdump as `/metadata` proves neither metadata encryption nor key availability. LP metadata is separate. Keymaster and Gatekeeper aborts still block confidence in key access. Preserve existing encryption and filesystem error evidence.
- **Persist and vendor init.** Generic `init.tulip.rc` runs early and late mounts against `fstab.tulip`. The Qualcomm diagnostic selects `hardware=qcom` with `fstab_suffix=tulip`. Saved `init.qcom.rc` imports `init.target.rc`, which reads `fstab.qcom`. That reference mounts ext4 persist at `/mnt/vendor/persist` and supplies modem, Bluetooth and DSP mounts absent from both generic product fstabs. It also marks metadata `formattable`. Verify the installed init imports, vold selection, `/dev/block/bootdevice` aliases, labels and mount order before reusing any reference assumptions. No formatting or repair is justified.
- **AVB.** Neither product fstab supplies first-stage `avb` flags. Obtain the matching signed boot and vbmeta descriptors, chain and rollback settings, partition verification flags and dm-verity configuration. Their absence here cannot establish the installed verification state. Preserve verified boot and enforcing SELinux.

## Checks and sources

Both `Product.test_default_and_init` and `Product.test_retrofit` passed in the isolated replay. GNU Make expansion with explicit ramdisk and vendor destinations confirmed both copies and the super partition selection. No matching product images were available.

See `android/device/generic/sdm660/tulip/{device.mk,BoardConfig.mk,init.tulip.rc,fstab.*}`, `docs/TULIP_ANDROID_FIRST_STAGE.md` lines 18–20, `CURRENT_STATUS.md` lines 19–33, `tests/qemu/tulip_demo.py` lines 29–80 and `scripts/make-tulip-early-log.py` lines 58–65. The saved comparison uses `out/tulip-services/public-reference/{fstab.qcom,init.qcom.rc,init.target.rc}`.
