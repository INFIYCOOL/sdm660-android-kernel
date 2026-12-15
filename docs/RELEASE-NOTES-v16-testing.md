# Linux 7.3.8 for Tulip and Whyred · v16 testing beta

This beta includes the upstream fix for Android property-service threads losing their filesystem root when PID 1 changes mount namespaces. The boot images contain a minimal ARM64 test init. They cannot start Android by themselves. Handset startup, hardware-backed keys and encrypted unlock remain unverified.

## Build and checks

* The [Neutron build](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49557751016) used `4724a53b942d90e6bdd391bd216af3df07ddd650`. The standard kernel includes SELinux, fscrypt and dm-crypt. Experimental QSEECom remains disabled.
* All 11 build payloads matched `SHA256SUMS`. All four DTBs have MSM ID `0x159 0`. Both Tulip test images have board ID `0x40008 0`. The Whyred Tianma test image has `0x30008 0 0x10008 0`. All three images passed the kernel, DTB, 4096-byte page and static ARM64 init checks.
* [ARM64 QEMU](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49563578351) reported `ANDROID-FEATURES: OK (0 failures)` on the standard kernel. A separate guest passed ten synthetic QSEECom lifecycle checks.
* `tulip-7.3.8-v16-prebuilt.zip` supplies AOSP kernel inputs for both native Tulip panels. All 96 entries in its checksum list passed, including 92 modules. Its SHA-256 is `cdc827ecac9d1860f043c42a2927b7a56c728260b9c15038caba45985f9890bc`.

## Android startup

The separate [Android 16 SDK debug run](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49553496437) used the same two VFS fixes. With the same enforcing policy as the [earlier run](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49528821009), property denials dropped from 20 to zero. Init acknowledged coldboot and reached `post-fs-data`. The clean-boot check failed on 92 `kdevtmpfs` denials. The guest skipped the missing userdata disk. Neither Zygote nor boot completion was observed.

The SDK uses emulator HALs. The last read-only Tulip capture showed repeated Keymaster and Gatekeeper aborts and a hardware entropy error. The handset still needs a matching Android product, functioning secure services and hardware testing. See `TULIP_SECURITY.md` and `FEATURE_MATRIX.md`.

Kern (OpenAI Codex) — Mainline Android kernel porting, debugging, hardware integration and QSEECom compatibility development.
