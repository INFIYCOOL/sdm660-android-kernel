# Tulip 7.3.8 · Android security and storage review

[Actions run 49152377259](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49152377259) · [Selected guest output](qemu-results.txt) · [Boot evidence](../../../docs/TULIP_SECURITY.md)

The last phone capture reached second-stage Android init. Both security services aborted before crash collection started. Neither the abort message nor the exact installed vendor library versions are available. The first priority is to isolate the shared failure before attempting a normal Android boot.

## Changes since 661d824

| Commit | Result | Scope |
|---|---|---|
| 174af51 | Wrote and linked encrypted crash files as the tombstoned UID with a test key. The original 96 MiB read-only F2FS fixture remained byte-identical. | QEMU only, with a disposable RAM snapshot. |
| 568073e | Translated shared buffer, listener and command arguments. Rejected a one-byte response overrun on a mapped DMA-BUF. | Test code with ARM32 and ARM64 layout checks. |
| f962117 | Added an optional second destination for staged trusted apps. Tests reject missing or obsolete staging, incomplete sets and image length overflow. | [Product option](../../../docs/FIRMWARE.md) disabled on the observed firmware mount layout. |
| 16ad5fe | Added app query and load validation, including the trusted app ELF class and the size of the combined image. | Ten ioctl encodings checked against the Xiaomi 4.19 header. No live TEE calls. |

GitHub Actions booted the existing [Neutron kernel](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49075197195) with a test init. It loaded 17 early and 75 additional signed modules. All 57 guest checks passed. Separate host and ARM user-mode tests checked the vendor ABI. The [existing Shenchao diagnostic](../b863606/README.md) remains the last distinct phone image. It contains 17 early modules and deliberately keeps eMMC read-only.

## Work in priority order

1. Match the installed HALs, `libkeymasterdeviceutils`, `libQSEEComAPI` and allocator to the [reference inventory](../../../docs/TULIP_SECURITY.md). Capture the earliest available abort text or backtrace from an authorized source. A ready listener property and a mounted firmware partition cannot prove a trusted app loaded.
2. Implement and test kernel-side buffer ownership, secure transport and listener lifecycle. Verify real Keymaster and Gatekeeper operations before treating encrypted storage as usable. Preserve enforcing policy and hardware-backed keys.
3. Validate hardware entropy, F2FS health, userdata decryption, cache and persist. Confirm tombstoned, vold, keystore, Zygote, System Server and Android ADB individually. These remain open on Tulip.
4. Use the [hardware matrix](../../../FEATURE_MATRIX.md) to track display, input, thermal and power management, radio, sound, cameras and remaining peripherals. Driver registration alone cannot establish physical behavior.
