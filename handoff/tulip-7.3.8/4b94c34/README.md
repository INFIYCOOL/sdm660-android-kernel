# Tulip 4b94c34 · F2FS casefold diagnostic

[Boot image](boot-tulip-qcom-casefold.img) · [Checksums](SHA256SUMS) · [Guest checks](qemu-results.txt) · [Serial capture](../../../docs/GETTING_THE_LOG.md)

For the Shenchao Redmi Note 6 Pro with the observed retrofit partition layout. The image keeps eMMC read-only. It cannot complete a normal writable Android boot. No physical result for this image is available yet.

| Check | Value |
|---|---|
| Image SHA-256 | `d18fb2f76e48896256eaf80dc39644148cecace4e996ca43e13cbd603db321bc` |
| Serial marker | `kernel+dtb sha256 prefix 5f34af44bbff4516` |
| Header | v0, 4096-byte pages, 18,034,688 bytes |
| Device | MSM ID `0x159 0`, board ID `0x40008 0` |
| Kernel | Linux 7.3.8-sdm660+ from [Neutron 49075197195](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49075197195), source 4b94c34 |
| Launcher | 1f34dbd, with the previously verified Qualcomm SDHCI path |

## What changed on the phone last time

The [28632a1 diagnostic](../28632a1/README.md) logged 234 seconds. USB configured, eMMC protection succeeded and p5 was identified as `ssd`. Five logical volumes and metadata mounted. Android entered second stage at 12.40 seconds. The previous generic block device denials and qseecomd exit loop disappeared. The listener property wait took 79 ms. This alone cannot prove secure app communication.

Keymaster 3.0 and Gatekeeper 1.0 each aborted 43 times. Android waited for `vdc keymaster earlyBootEnded` and the security maintenance service. No Zygote start or kernel panic appeared. The read-only diagnostic could not create /data/tombstones. Tombstoned exited 43 times. The serial log contains no HAL abort message.

## Kernel fix and evidence

The earlier kernel omitted `CONFIG_UNICODE`. The [F2FS mount checks](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/fs/f2fs/super.c#L1553-L1557) reject casefold filesystems in that configuration. The handset reported userdata mask `0x1499` and cache mask `0x0499`. Both use encryption, extra attributes, project quota, quota inodes and verity. Only userdata has casefold. The old diagnostic's read-only guard could already prevent Android's writable mount before that kernel check.

Both compiler scripts now check the resolved configuration. The new Neutron build includes Unicode. Kernel, module archive and config hashes match the [46 successful guest checks](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49095684845). The guest loaded 82 modules, compared Unicode spellings in a casefold directory and checked encrypted file recovery after unmount, keyless lookup and key restoration on disposable filesystems. The first guest attempt exposed a quota ID error in the fixtures. Explicit root ownership fixed both tests with quotas still enabled.

The packaged phone image contains 17 matching signed early modules, the original AOSP first-stage init and the read-only retrofit fstab. Native and ARM64 launcher tests, 18 second-stage fixture tests, 11 demo tests and two product makefile tests passed. These checks do not exercise the installed proprietary HALs.

## Reading the next capture

1. Match the serial marker. Check the eMMC guard and GPT identities. The probes require read-only block devices. They compare both F2FS superblock copies and report whether saved error bits exist. They attempt only temporary read-only mounts with F2FS recovery or ext4 journal replay disabled. Each successful mount is released before Android starts.
2. Compare the userdata, cache and persist probe results with Android's later writable mount attempts. `mounted` establishes kernel mount support only. The probes neither unlock files nor run fsck. Existing `invalid_blkaddr` reports need separate assessment with a verified backup before any repair. Do not format or enable writes to get past this diagnostic.
3. Compare early QSEECom, ION, DMA heap and TEE node presence with the service failures. Presence before Android cannot establish the vendor ABI. Absence at this point cannot rule out later module registration. The next security work needs a HAL abort reason or matching vendor service and library versions, listener contracts and memory allocator details. Do not substitute a fake keystore or disable encryption.
4. Watch for hardware RNG ENODEV, remaining SELinux denials, IPA, encrypted userdata, Zygote and Android ADB. Hardware acceleration, radios, audio, charging, sensors and cameras still need physical validation.

## Separate Android product work

Commit dc11ea2 changes the source product under `android/device/generic/sdm660/tulip`. It installs the hardware init file in the [AOSP import location](https://android.googlesource.com/platform/system/core/+/refs/heads/android16-release/rootdir/init.rc), selects `a800000.usb` for the [AOSP USB gadget](https://android.googlesource.com/platform/system/core/+/refs/heads/android16-release/rootdir/init.usb.configfs.rc), and retries remote processors after vendor module loading. It provides partition labels and limits the new fsck rule to two partition-number attributes.

For an integrator with matching retrofit LP metadata, the optional make input is `TULIP_FSTAB=device/generic/sdm660/tulip/fstab.retrofit-f2fs`. It selects the physical system partition for LP metadata and preserves the observed userdata encryption policy. The default physical target remains unchanged. This option does not build a super image or convert partitions. The policy lookup checks used both platform paths. A full AOSP policy compile and ROM build were outside this kernel run. The phone image still uses the installed Qualcomm vendor configuration.
