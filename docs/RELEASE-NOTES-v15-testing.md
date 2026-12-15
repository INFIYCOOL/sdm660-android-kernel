# Linux 7.3.8 for Tulip and Whyred · v15 testing beta

This is a kernel development build. The three boot images contain a minimal ARM64 test init. They do not contain Android or a recovery environment. No handset boot of this build has been verified.

The [Neutron build](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49451971066) used commit `8b09088d14424e126293c234ccd1c2e5a00fbf31` on `tulip-driver-5b`. The standard configuration keeps the experimental Tulip QSEECom driver disabled. Linux storage encryption, dm-crypt and SELinux support are built in.

## Contents and verification

* `SHA256SUMS` covers the 11 CI payloads, including the kernel, appended Tulip kernel, four DTBs, modules, config and three test images. The separate `SHA256SUMS-extra` covers the supporting files and prebuilt archive.
* Both Redmi Note 6 Pro images have exact board ID `0x40008 0`. The Redmi Note 5 Pro Tianma image and both Whyred DTBs have `0x30008 0 0x10008 0`. All four DTBs have MSM ID `0x159 0`. Each image matched its kernel and DTB, a 4096-byte page size and a static ARM64 test init.
* `tulip-7.3.8-v15-prebuilt.zip` contains kernel inputs for an AOSP build with both Tulip panels and 92 vendor modules. All 96 internal SHA-256 entries passed. The archive SHA-256 is `715414e47b3209d443bb49bad5d1f6db4893aff174e819810bff5a926f391422`.
* [ARM64 QEMU](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49454754256) booted the standard kernel with its signed modules. Synthetic tests covered ext4 and F2FS fscrypt v2, Unicode lookup and remount. A separate disposable guest passed ten DMA-BUF, listener and shared-client checks.
* A [separate gated build](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49451971183) linked the experimental driver and checked 92 vendor modules, 17 early modules and 5,003 symbol versions. Host, ARM32 and ARM64 ABI tests passed. The cold image and listener experiments compiled in isolation.
* The Neutron build reported zero compiler warning categories. Git reported an extra blank line at the end of a file in `0013-net-ipa-sdm660-v2.6L-BAM.patch` during preparation. Actions also reported a Node 20 deprecation for checkout and artifact upload.

## Android and hardware status

The previous read-only phone diagnostic recorded Keymaster and Gatekeeper aborts and a hardware random source error. Secure app loading, listener transport, hardware entropy, encrypted unlock and normal framework startup remain unverified. The virtual tests use synthetic keys. See `FEATURE_MATRIX.md` and `TULIP_SECURITY.md` for the outstanding hardware work.

Kern (OpenAI Codex) — Mainline Android kernel porting, debugging, hardware integration and QSEECom compatibility development.
