# Tulip mainline port | Claude handoff | 5 December 2026

**Resume from `mainline-android-port`.** The kernel is Linux 7.3.6. Android first-stage init has mounted system and vendor and switched root on two QEMU layouts. The next milestone is the installed system's real init loading SELinux policy and starting second-stage services. The last hardware capture is from a 7.2.3 diagnostic. There is no confirmed Android boot to the lock screen on Tulip. [Test evidence](VALIDATION.md) · [Next work and owner instructions](NEXT.md)

## What is backed up

| File in this directory | Use |
|---|---|
| `port-from-v14.mbox` | Source changes and handoff documents since main commit `b3b51a8c5f9fd5e6ca92d2f5d1b406b6b9653c15`. Apply once on that base. It includes the standalone series fix and first-stage work. Earlier port work is already in that base. |
| `images/boot-tulip-android-7.3.6-physical.img` | Shenchao board, Neutron kernel, generic AOSP API 36 first-stage init, physical system and vendor. |
| `images/boot-tulip-android-7.3.6-logical-system.img` | Same kernel and init; Android logical partitions with LP metadata in the physical system partition. |
| `images/boot-tulip-shenchao-adb-7.3.6-788716e.img` | Diagnostic countdown with authenticated ADB, GPU firmware and read-only partition-signature reporting. Access uses the existing PC diagnostic key. |
| `SHA256SUMS` | SHA-256 of the three image files and the review mbox. Verify from this directory with `sha256sum -c SHA256SUMS`. |
| `logs/` | Last 40 QEMU console lines printed by the passing Actions job for each Android layout. |

The separate **local backup ZIP** in the Codex project's `review/` directory includes a standalone Git bundle with branch history and these image blobs, plus the handoff documents and mbox for immediate review. To restore after extracting it in the permitted projects folder:

```bash
git clone -b mainline-android-port tulip-port.bundle sdm660-android-kernel-restored
cd sdm660-android-kernel-restored/handoff/tulip-7.3.6
sha256sum -c SHA256SUMS
```

For patch review on a clean checkout of the v14 base, use `git am /path/to/port-from-v14.mbox`. A clone of the backed-up branch already contains these commits. The packed images are delivered alongside the mbox. The private ADB credential stays on its original PC. To make a diagnostic for another PC, build against that PC's public key with `scripts/make-tulip-adb-image.sh`.

## Where to look in the source

| Area | Entry points |
|---|---|
| Kernel revision, patches, configuration | `scripts/prepare-kernel.sh`, `patches/000*.patch`, `configs/sdm660_android_defconfig`. Kernel source is pinned to `0118400a8373373d698f86f4a123f190d423a7ca`. |
| Android first-stage packaging | `scripts/make-tulip-android-image.sh`, `android/device/generic/sdm660/tulip/fstab.ramdisk`, `fstab.logical`, and `scripts/tulip-firmware.sh`. [Build inputs, commands and fixture reproduction](../../docs/TULIP_ANDROID_FIRST_STAGE.md) |
| Keyed diagnostics | `scripts/make-tulip-adb-image.sh`, `scripts/capture-tulip-adb-log.sh`, `tests/minimal-initramfs/`. The capture script targets the diagnostic USB serial. |
| Emulator verification | `.github/workflows/bughunt-qemu.yml`, `tests/qemu/test-android-first-stage.sh`, `tests/qemu/first-stage-handoff.c`. Enable the workflow input `android_first_stage=true`. |
| PC workspace | Kernel checkout at `/home/infiycool-013/Projects/Github/sdm660-android-kernel-port`. Review archives at `/home/infiycool-013/Projects/Codex/sdm660-android-kernel/review`. Earlier local phone captures are in `out/tulip-adb/`. |

The port reuses the verified 7.3.6 Neutron kernel in `out-73/`. The PC only repacks the ramdisk. Google's ARM64 API 36 revision 2 SDK provides the static Android init. The builder selects the generic archive, supplies Tulip's fstab, and checks the input digests and finished boot header. It supports a matching external fstab via `TULIP_FSTAB`. An Android boot candidate uses its normal system-side init and services after switching root. The diagnostic image runs its own PID 1 and USB daemon.
