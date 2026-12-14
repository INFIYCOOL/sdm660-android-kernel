# Tulip remaining work · 14 December 2026

The main checkout is at `cba306f`. The isolated [12-patch candidate](series) is available as [one combined patch](rowan/tulip-5b-integration.patch). [Client accounting](rowan/README.md), [cold staging](rowan/cold/README.md), [listener mapping](rowan/listener/README.md) and [additional ABI tests](elara/ABI-UNLOAD.md) are separate follow-ups. The [offline results](README.md) cover host and emulated behavior.

## First encrypted Android startup

Juniper reported that the saved serial capture leaves both HALs unknown in the threadtime reader. The [reader policy review](maren/early-reader.md) found no confirmed authorized early reader on the installed user build. The [two-feed prototype](lyra/two-feed/README.md) needs independently verified origin, boot identity, continuous coverage and clock bounds. The [Android preflight](maren/preflight/README.md) needs the reviewed matching ZIP, stage and records. The [entropy diagnostic](elara/rng/README.md) needs observations bracketing seeder startup.

| Priority | Work and owner | Evidence needed to close it |
|---|---|---|
| 1 | Identify the two HAL crashes · Lyra and Maren | Match the first Keymaster and Gatekeeper failures to service PIDs, the installed binaries, allocator and same-boot error evidence. The diagnostic recorded 43 aborts each. Both services use the same utility in the references. The first abort predates tombstoned. |
| 1 | Compile the candidate · Elara | Run the manual workflow in a fresh Neutron tree. Check default-off configuration, actual ARM32 and ARM64 ABI execution, newly built SCM and driver objects, full kernel link and module compatibility. The isolated assignment excludes local kernel builds and remote operations. |
| 1 | Establish the Android product · Maren | Match the installed build and obtain its target-files, selected device manifest, vendor image, platform policy and compiled enforcing policy. Check the node rule, character-device label, HAL ownership, VINTF declarations, installed dependencies, vendor init and fstab. The physical demo profile differs from the observed five-volume retrofit. |
| 1 | Restore hardware entropy · Elara | Establish why the hardware read returned `ENODEV` and demonstrate a real supported source for Android. |
| 2 | Finish the required QSEECom paths · Rowan | Verify heap 27, feature 15, secure memory visibility, firmware class and exact call definitions. Review client references. Complete authenticated app and matching common-library load when absent, listener registration, receive, reply and removal, modified descriptors, required service and app commands, and safe suspended-transaction completion. Retain buffers while secure ownership is uncertain. |
| 2 | Verify keys and storage · Rowan and Maren | Confirm Keymaster and Gatekeeper registration, key operations, credential verification and `earlyBootEnded` completion. Establish partition extents, AVB, F2FS health and encryption compatibility. Verify metadata, cache, persist and encrypted userdata through unlock and reboot with SELinux enforcing. |
| 3 | Reach a usable UI · Lyra and Rowan | Confirm writable Android startup, coldboot, service managers, Zygote, system_server, `sys.boot_completed=1`, visible lock screen, touch, accelerated rendering and USB. Keep the separate SDK coldboot permission failure tracked independently. |

## Device completion and beta readiness

The feature matrix has 22 entries. These are subsystem statuses, not effort estimates. Some entries overlap the startup priorities above.

| Recorded state | Areas |
|---|---|
| Blocked (2) | Vendor QSEECom, hardware entropy |
| Partial (8) | Boot and USB, storage and keys, display, touchscreen, GPU, eMMC and SD, sensors, haptics |
| Untested (12) | Buttons, charging and fuel gauge, Wi-Fi, Bluetooth, audio, voice and SMS, mobile data, GPS, backlight and LED, infrared, fingerprint, cameras |

Verify both panel configurations where supported, battery and thermal behavior, sleep and resume, repeat boots, USB transfers, audio provider selection, radio firmware and data paths. Complete the Android build, module and policy checks. Recheck the guest regression suite, review warnings, validate Tulip and Whyred boot images and board IDs, and package matching artifacts with checksums and evidence for a beta. Publication is outside the current assignment.

Evidence comes from `CURRENT_STATUS.md`, `FEATURE_MATRIX.md`, `docs/TULIP_SECURITY.md`, `docs/TULIP_DEMO_ROM.md`, `handoff/tulip-7.3.8/b863606/README.md` in the port checkout and the [driver handoff](../HANDOFF.md). The read-only diagnostic cannot establish normal writable Android startup.
