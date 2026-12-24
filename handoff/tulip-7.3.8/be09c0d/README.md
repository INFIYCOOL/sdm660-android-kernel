# Tulip 7.3.8 Android integration review

The review starts at `3cb8e61` on `mainline-android-port`. [Neutron run 49075197195](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49075197195) built kernel `4b94c34`. [Guest run 49124942344](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49124942344) tested that kernel with the product sources and guest tests at `be09c0d`. The kernel, module archive and resolved configuration hashes match the downloaded build. [Console results](qemu-results.txt) cover 52 checks with zero failures. No handset test, Android product build or release was performed in this round.

## Changes for review

| Commit | Change and verification |
|---|---|
| `25811ab` | Added `qcom_pd_mapper` and `qcom_sns_reg` before the DSP drivers. The guest loaded 17 early and 75 additional signed modules and exercised QRTR, DMA heap, FunctionFS and encrypted casefold lookup. |
| `90faa3f` | Selected kernel QRTR and PD mapping on Tulip. RMTFS publishes its storage service before starting MSS. The backing partitions stay read-only and modifications live in RAM. Sensor staging prefers `sns.reg-xiaomi,tulip`. |
| `e1219b5` | The earlier guest reported 49 passes despite an incomplete initramfs and missing regulatory data. The 2 GiB guest now requires full extraction of all four filesystems and rejects regulatory database errors. [Firmware provenance](../../../docs/FIRMWARE.md) |
| `5b5045c`, `4bbc341` | Added offline service and ELF inventory, including runtime-loaded HAL candidates and allocator imports. Firmware staging handles `keymaster64` and `keymaster` independently. The 37-file synthetic tree passed, including rejection of incomplete replacement sets. |
| `51ade78` | Validated RMTFS region attributes and bounded shared-memory transfers. GCC and Clang fixtures covered missing and malformed attributes, region bounds, cleanup, MSS selection and read-only backing files. |
| `b88d096` | Exercised key removal on mounted filesystems, failed lookup while locked, key restoration and data recovery. Read-only F2FS tests preserved `invalid_blkaddr` in both superblock copies on both disposable layouts. |
| `be09c0d` | Fixed default transfer window and end-of-file handling. The ARM64 guest ran a statically linked `tqftpserv` built from the product source, discovered it via the kernel name service and checked two 512-byte blocks and an empty final block. The peer and data were local to the guest. |

The guest console includes one expected dm-verity correction in a deliberately damaged fixture. The virtual `gpio-keys` device still defers for lack of a GPIO. Neither result establishes physical button operation. The GCC and Clang host checks link the sources in the Android build definitions against the host C library. A wildcard compile also flagged an uninitialized count in the unused `rmtfs/qmi_tlv.c`. Neither Android.bp nor the upstream Makefile builds that file.

## Reproduce the checks and archive

Run from the port root. Extract the complete Neutron artifact into `out/neutron`. The package script requires a new destination. The GitHub workflow runs the host checks and boots the guest.

```sh
python3 -I -B tests/test-tulip-product.py
python3 -I -B tests/test-tulip-vendor-services.py
CC=gcc bash tests/test-tulip-rmtfs.sh
CC=clang bash tests/test-tulip-rmtfs.sh
bash tests/test-stage-firmware.sh
python3 -I -B scripts/package-tulip-prebuilt.py out/neutron out/tulip-aosp.zip
gh workflow run bughunt-qemu.yml --repo INFIYCOOL/sdm660-android-kernel --ref mainline-android-port -f neutron_run=49075197195
```

The review archive `tulip-7.3.8-49075197195-92-modules-aosp.zip` has SHA-256 `2dd5283f4682741d6c5ee733ee5d0254fe9b078a15edf8a07c1b3964b6369071`. All 96 payload checksums were verified independently. It contains `Image.gz`, two native panel DTBs, 92 modules, the built configuration and a checksum manifest. Use its `device/` subtree with this branch's Android sources. Choose `TULIP_PANEL=shenchao` for Shenchao. **This ZIP is a build input. Do not flash it.** The regulatory database lives in the product source. Proprietary vendor files are excluded.

## What blocks framework startup

The last handset capture reached second-stage init and mounted the five logical volumes, metadata and the modem, Bluetooth and DSP firmware partitions. Keymaster 3.0 and Gatekeeper 1.0 each received SIGABRT 43 times. The public reference implementations share a loader that imports the QSEECom API. The installed binaries and first HAL abort reason remain unknown. See [service dependencies, reference hashes and offline comparison](../../../docs/TULIP_SECURITY.md). Hardware RNG also returned ENODEV.

For the next comparison, use the installed build's extracted vendor tree or an existing crash log from that build. Check service paths, passthrough implementations, QSEECom listener and app interfaces, the installed ION backend and trusted app names. The generic source product and installed Qualcomm vendor use different service packages.

The [existing Shenchao diagnostic](../4b94c34/README.md) has serial marker `5f34af44bbff4516` and keeps eMMC read-only. Its mount probes have no handset result yet. The guest saved-flag test uses valid block addresses. It cannot rule out damage, establish real key access or validate a writable Android boot. Zygote, system_server, HAL policy, Android ADB, physical radios, graphics, sensors and the other [hardware checks](../../../FEATURE_MATRIX.md) remain open.
