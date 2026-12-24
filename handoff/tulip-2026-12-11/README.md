# Tulip Android port handoff · 11 December 2026

Resume on `mainline-android-port`. This checkpoint follows the December 5 handoff at `ab6d08a` and the F2FS security-label commit `7f83f94`. Linux 7.3.6 has reached the serial diagnostic on Tulip. Booting the installed Android userspace on this handset remains unverified. The current test scope is emulator only.

The entries below record checkpoint `65f0092`. [Subsequent kernel fixes, Android boot images and emulator results](kernel-progress.md)

## Changes since December 5

| Area | Change and evidence |
|---|---|
| Storage and Android init | Added a mixed layout with logical system and physical vendor. Both Android candidates below package the pinned API 36 init and board fstab. Explicit ROM fstabs are preserved verbatim. |
| Vendor modules | Added the missing qcom-pbs dependency. Verified the 79 selected vendor modules, their hard dependencies and the init load list against Neutron artifact 48546882991. GCC and Neutron workflows now run that check. |
| Display and GPU | Patch 0009 enables PM660L WLED string detection in both Tulip DTBs. The serial capture described in the firmware notes showed both command-processor firmware files loading. Visible panel output, WLED fault recovery and a completed GPU submission still need hardware evidence. |
| Android product and emulator | Added a Shenchao demo product, target-files validation and an SDK second-stage control. Both host test suites and the offline GPU image packaging regression passed at handoff. A full demo ROM build and real Android second-stage boot remain open. |
| Logging | The capture script now also supports the USB serial interface used by the countdown diagnostic. |

## Boot candidates

Both files in [images](images/) use the Neutron kernel from run 48546882991 and the updated Shenchao DTB. Both have logical system, with LP metadata in the physical system partition. The filenames distinguish the source of **vendor**.

| Filename | Vendor source |
|---|---|
| boot-tulip-shenchao-logical-vendor.img | Logical volume mapped through device mapper |
| boot-tulip-shenchao-physical-vendor.img | Standalone physical vendor filesystem |

Verified the image headers, exact kernel and DTB bytes, board IDs, init digest, firmware bytes and first-stage fstab from both packed images. Run `sha256sum -c SHA256SUMS` here. The two serial diagnostic binaries live in the local review ZIP under `diagnostics/`. Their hashes are recorded in `DIAGNOSTIC-SHA256SUMS`. The GPU diagnostic uses the original CI DTB. The WLED diagnostic uses its patched counterpart. [Firmware evidence and GPU diagnostic reproduction](../../docs/FIRMWARE.md)

## Where to resume testing

1. Exercise the mixed layout with a disposable QEMU disk containing logical system and a separate physical vendor. Require the expected mounts, switch-root and handoff marker. The earlier passing virtual tests covered physical GPT and fully logical vendor. The new mixed image has passed packaging checks only.
2. Run the SDK control using the port workflow's `android_second_stage=true` input. Preserve the first failing init message or the real `init second stage started!` line. A host test or the synthetic PID 1 handoff alone cannot establish that result. [First-stage and SDK workflow instructions](../../docs/TULIP_ANDROID_FIRST_STAGE.md)
3. Test a built Tulip demo target-files package separately. Check enforcing SELinux, service manager, zygote and eventually `sys.boot_completed=1`. Record the last milestone actually observed. [Demo product instructions](../../docs/TULIP_DEMO_ROM.md)
4. The handset capture showed LP geometry on system and an ext-family signature on vendor. This is insufficient to choose either image for the handset. The remaining board-layout question is whether vendor appears as a logical partition or supplies LP extents. Keep handset testing with the owner.

The local review ZIP and standalone mbox are in the Codex project's `sdm660-android-kernel/review/` folder. Apply the mbox to `ab6d08a` to reproduce this checkpoint from the December 5 backup. The mbox includes both Android images. The ZIP also contains the handoff, both serial diagnostic images and their checksums. Raw handset logs and local credentials stay on the PC.
