# Validation and port history

## Confirmed on the phone

An earlier 7.2.3 Neutron diagnostic reached PID 1 at 1.91 s and configured ADB at 3.32 s. The 85.42 s capture ended with 100 s on its intentional countdown. Mainline saw physical labels for system, vendor and userdata on mmcblk1. That label list cannot determine whether the partitions contain filesystems or retrofit LP metadata. The bootloader selected the Shenchao E7T panel by name. The physical panel ID was not read.

The display driver registered msmdrmfb. Adreno loaded `a530_pm4.fw` and `a530_pfp.fw`, then GPU initialization failed with `-2` when it requested `a512_zap.mbn`. The later image includes this signed payload at the requested path. Secure-world acceptance and working acceleration on the handset are open. The log also reported no sound card and a regulator voltage-range warning. The diagnostic's USB close fix removed the repeated long countdown stalls in that capture. Original local evidence is `out/tulip-adb/tulip-kernel-NNeXCWVa.log` in the port checkout.

## Kernel and packaging changes

| Commit or range | Change |
|---|---|
| Through `425c98f` | UID accounting, checked kernel builds and DTBs, early transport, diagnostic init, keyed USB log capture and reconnect handling. |
| `8f06c71` through `1156922` | DPU clock timing, separate Shenchao board variant, both Adreno command-processor files, nonblocking diagnostic progress during serial drain. |
| `322d1a3` through `84779d0` | Added the signed GPU zap payload, mapped Tulip internal eMMC to mmc0 to match LK, and added read-only partition-signature logging. Corrected repeat patch preparation. |
| `3e530e8`, `b3b51a8`, `788716e` | Main incorporated the port and migrated to Linux 7.3.6. The port fast-forwarded and included patch 0008 in the standalone 7.3 series. |
| `980986f` | Added real AOSP first-stage boot images on Tulip, physical and logical fstabs supporting ext4 and EROFS, and shared GPU firmware packaging. |
| `6d66190`, `f88e078`, `607274d` | Added first-stage CI, corrected virtual disk discovery, and added a separate retrofit scenario. |

The public v14 Shenchao test image and this handoff's images have different ramdisks. The public image has the diagnostic init only. The two Android images here include real AOSP init; the keyed diagnostic includes the PC's public key and log daemon. [v14 release](https://github.com/INFIYOP/sdm660-android-kernel/releases/tag/v14-testing)

## Confirmed in QEMU on port source 607274d

Both runs used a QEMU-configured build of the pinned kernel and the corresponding Android ramdisk. First-stage init in each image is the static ARM64 Android executable with SHA-256 `791508ed71b84ee8869417ee751966d3bf337ec6a2b99cd34f1d34cc3ec6119b`. The fixture's system partition carries a small test executable at `/system/bin/init`. It checks PID 1, argument `selinux_setup`, distinct read-only system and vendor mounts, and a marker on vendor. Only the virtual system partition contains this test executable. [Passing CI run for both layouts](https://github.com/INFIYOP/sdm660-android-kernel/actions/runs/47513459226)

| Layout | System | Vendor | Result |
|---|---|---|---|
| Physical GPT | `/dev/block/by-name/system`, ext4, mount at 84.17 s | `/dev/block/by-name/vendor`, ext4, mount at 84.72 s | Handoff passed at 85.76 s, clean power down. |
| Retrofit with LP metadata in system | `/dev/block/dm-0`, ext4, mount at 84.79 s | `/dev/block/dm-1`, EROFS, mount at 85.16 s | Handoff passed at 86.28 s, clean power down. |

The initial emulator failure was a test setup issue. Android recognized the GPT partition UUID but could not classify a plain virtio-blk parent for its by-name links. Giving the virtual disk a SCSI parent fixed discovery without changing the handset images. [Original failure](https://github.com/INFIYOP/sdm660-android-kernel/actions/runs/47489478064) · [Physical retest](https://github.com/INFIYOP/sdm660-android-kernel/actions/runs/47511540484)

These results cover first-stage mounting and the exec handoff. Real second-stage SELinux policy loading, Android services, boot completion, and 7.3.6 handset behavior still require evidence.
