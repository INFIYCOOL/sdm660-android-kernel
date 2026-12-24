# Tulip mainline Android kernel checkpoint

Target hardware is the Snapdragon 636 Redmi Note 6 Pro. This branch uses the SDM660-family mainline tree with Linux 7.3.8 stable updates and Android 16 / API 36 as the userspace control. Source changes start after the December 11 backup at `65f0092`. [Pinned kernel](https://github.com/sdm660-mainline/linux/commit/7932d6f404dee758d47fd428c8ea7867b3202fb6)

## December 12 update

[Linux 7.3.8 build results, images, emulator evidence and next tests](../tulip-7.3.8/README.md)

- Integrated upstream SDM660 changes for Wi-Fi, ADSP and SMP2P, both kernel.org stable updates and the experimental IPA v2.6L series. [Version and patch provenance](../../docs/UPSTREAM_7.3.md)
- Enabled IPA and BAM in the Tulip DT and added IPA and RMNET to the 81-module vendor list. A separate three-module manifest supplies RNG and Novatek input for first-stage init. The Android build preserves signed kernel objects.
- Added conversion of stock WCN3990 board records. Verified 25 QMI IDs, calibration bytes and firmware capability fields offline. [Firmware notes](../../docs/FIRMWARE.md)

## What changed

| Area | Change | Evidence |
|---|---|---|
| Android memory and scheduling | Enabled the legacy cpuset controller and user-mode userfaultfd needed by Android's task profiles and runtime. | Guest mounts the controller, reads its CPU and memory masks and negotiates UFFDIO_API. |
| Storage power | Removed unsupported eMMC current-limit constraints from PM660L L4B. | Source and DTB checked against the RPM regulator driver. Handset behavior after the change is unverified. |
| Panel | The NT36672A driver stops after a power-on failure and balances reset and supplies after failed DSI initialization. | Exercised both errors and a successful retry with a host harness. |
| Early drivers and firmware | Package qcom-rng, rng-core and novatek-nvt-ts from the matching build in the boot ramdisk. Include the Android product's vendor firmware search path. | Both image and module archive digests verified. The packer checks actual module bytes, the dependency index, vermagic and the load list. |
| Networking | Fixed quota2 revision 3 grow/invert and no-change exhaustion handling. | Compared the actual C match functions for 1,536 packet decisions across all flag combinations. Compared return value, counter and notification count. Full netd and netlink delivery remain untested. [Android common reference](https://android.googlesource.com/kernel/common/+/57859eef8e70916aab4eb201c32115bacd754f25/net/netfilter/xt_quota2.c) |
| Verified boot | Enabled built-in dm-verity forward error correction. Android supplies FEC options for AVB descriptors with parity data. | A disposable fixture contains one deliberately damaged byte and parity for recovery. The generic bring-up fstabs still lack a product AVB policy. [Android fs_mgr](https://android.googlesource.com/platform/system/core/+/refs/heads/android16-release/fs_mgr/libfs_avb/avb_util.cpp) |
| Build reproducibility | The preparer now recognizes a patch that changes a file introduced by an earlier patch. | The original 12-patch test verified repeat application, upgrade from 11 patches, conflict rollback and preservation of the caller’s Git index. The upgraded preparation path includes both sides of the IPA file renames. |

## Cross-check of the two supplied reports

The overview used the older 7.2.3 status and misidentified the SoC. The existing Tulip serial capture records `Linux 7.3.6-sdm660+`, execution of diagnostic PID 1 and internal eMMC. The capture lacks a digest of the boot image actually loaded, so the newer images have no handset result attributed to them.

The detailed audit correctly identified the quota2 discrepancy and the need for runtime tests. The suggested touchscreen address change would redirect normal touch-report reads. Xiaomi's reference driver sends those reads to firmware address `0x01` and uses `0x62` for hardware commands. Mainline reads through its I²C client, which Tulip declares at `0x01`. [Driver comparison](../../docs/REFERENCE_4_19.md)

The first SDK control already logged enforcing SELinux, second-stage init at 137.696 seconds and ueventd at 189.147 seconds. Its automated mount gate failed after console rate limiting suppressed several mount messages. The rerun records userspace kernel messages and exposes a virtio RNG to the emulator. [Original SDK control](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48780036840)

## Remaining verification

Tulip Android framework startup, panel output, touch events, GPU rendering, Wi-Fi, audio, cellular and camera still need target evidence. The saved partition signatures support two vendor layouts. Distinguishing them requires the installed layout's LP partition and block-device tables. The emulator tests use disposable disk fixtures. Neither candidate formats userdata. Android file encryption, metadata encryption and AVB verification of an installed product are separate checks. [Per-device status](../../FEATURE_MATRIX.md)
