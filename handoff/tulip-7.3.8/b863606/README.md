# Tulip 7.3.8 · read-only firmware and storage diagnostic

[Boot image](boot-tulip-qcom-firmware.img) · [SHA-256 checks](SHA256SUMS) · [Selected QEMU output](qemu-results.txt) · [Capture instructions](../../../docs/GETTING_THE_LOG.md)

For the Shenchao Tulip with the observed retrofit layout. Use only for temporary diagnostics. The eMMC guard prevents a normal writable Android boot. No phone test was performed in this round.

## Identify this image

| Item | Value |
|---|---|
| Image SHA-256 | `9df028be2278cc70d03af417f286859b722814e28422d00e63e0f9687c796de1` |
| Image length | 18,276,352 bytes |
| Serial evidence | `firmware-v1` plus kernel and DTB prefix `5f34af44bbff4516` |
| Base | [4b94c34 casefold image](../4b94c34/README.md) with Linux 7.3.8-sdm660+ and 17 signed early modules |
| Diagnostic source | b863606, built in [Actions 49148155936](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49148155936) |

The image comparison verified identical kernel, Shenchao DTB, command line and 53 other ramdisk entries, including the original Android init, fstab and all 17 modules. Only the diagnostic launcher changed. The kernel prefix alone cannot distinguish the two images.

## Read the first boot evidence

- Verify the controller and eMMC read-only messages. Preserve the F2FS feature masks, superblock agreement, saved errors, individual mount results and pre-init device summary.
- The new probe looks for one exact modem GPT label on mmcblk0. It skips absent or duplicate labels. It checks the kernel read-only flag before mounting VFAT with execution, device nodes and setuid disabled. It unmounts before the Android handoff. A failed read-only guard or unmount halts the handoff.
- The `firmware-v1` line records errno and metadata for keymaster, keymaster64, gatekeeper, cmnlib and cmnlib64 under image/. A 1 means a nonempty regular .mdt file exists, 0 means absent and -1 means unknown or invalid. No file contents are read. Some builds use Keymaster for both services. A missing standalone gatekeeper header alone cannot diagnose the aborts.
- Presence does not establish that firmware segments are complete, the HAL can access them under Android SELinux or TrustZone can load them. Check [vendor service evidence](../../../docs/TULIP_SECURITY.md) and use a matching vendor inventory or an existing HAL abort message to select the next change. No security services or encryption checks were bypassed.

## What was verified off the phone

The review starts at 898cd25. Commits 41cdfc7, 5e38914 and 68e81dd fix QMI encoding and exercise RMTFS over guest memory with a synthetic modem partition. Commit a9c939a checks built-in storage prerequisites and reads synthetic Keymaster files as UID/GID 1000 on read-only VFAT. Commit 4f7d673 handles interrupted uploads, duplicate blocks and gaps in the Qualcomm transfer daemon. The new file is published only at completion. Host GCC and Clang fixtures passed. The ARM64 guest verified replacement of a 1024-byte fixture by a 519-byte transfer.

The [QEMU run](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49148155936) passed 55 checks with 17 early and 75 additional signed modules. It tested the same firmware metadata code on a disposable VFAT loop image. Native and ARM64 launcher tests cover guard failures. The product daemon and its policy are separate from the phone ramdisk. Commit dbc5652 restricts rename and removal permissions to the transfer directory. Nine product tests and six local libselinux label lookups passed. Combined policy compilation and physical DSP and modem operation still require Android integration.

The last handset log came from 28632a1. Keymaster and Gatekeeper each aborted 43 times without a captured abort message. No newer physical evidence establishes the vendor QSEECom interface, hardware entropy, encrypted userdata, cache, persist, Zygote, system_server or Android ADB. The diagnostic cannot establish writable storage health. Preserve any invalid block warnings for assessment without formatting or repair.
