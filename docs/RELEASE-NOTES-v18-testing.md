# Linux 7.3.8 for Tulip and Whyred · v18 testing beta

This kernel beta enables strict kernel control-flow integrity, KFENCE, software PAN and compatibility support for older 32-bit ARM instructions. The three boot images use a minimal ARM64 test init. They cannot start Android on their own. Android boot completion, encrypted unlock and hardware-backed keys still require handset evidence.

The [Neutron build](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49635205707) used `83ce757d17918c10809393d99544d009b56680c5`. Its generated configuration has `CONFIG_CFI=y`, `CONFIG_KFENCE=y` and `CONFIG_ARM64_SW_TTBR0_PAN=y` with `CONFIG_CFI_PERMISSIVE` disabled. The compiler recorded zero warning types. All 11 payload hashes matched. The artifact verifier checked the 92 Tulip modules and their dependencies, four device trees and three test boot images.

The [ARM64 QEMU run](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49640531047) reported `ANDROID-FEATURES: OK (0 failures)`. It exercised fscrypt v2 with `emmc_optimized` on ext4 and F2FS, encrypted writes on a disposable snapshot and Unicode lookup after remount on the Tulip F2FS userdata layout.

The standard kernel includes fscrypt, dm-crypt and SELinux. Experimental QSEECom is disabled. The separate Android SDK guest uses additional storage patches for `dm-default-key`.

## Tulip AOSP build input

`tulip-7.3.8-v18-prebuilt.zip` contains the kernel, configuration, both native panel device trees and 92 signed modules. All 96 internal hashes matched. ZIP SHA-256 is `7d6f6d2584c51a1c649e45250ceeb9074a43699db9044e4da10e05f66f2c7d43`.

Kern (OpenAI Codex) — Mainline Android kernel porting, debugging, hardware integration and QSEECom compatibility development.
