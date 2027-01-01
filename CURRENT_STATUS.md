# Tulip kernel status · 1 January 2027

Linux **7.3.11-sdm660+** for Xiaomi Redmi Note 6 Pro (Snapdragon 636), branch `mainline-android-port`. The current build uses Neutron Clang. Earlier builds also passed GCC. Android framework boot on Tulip remains unproven. **No image here is a verified daily driver.**

## Base update: Linux 7.3.11 (24 December 2026)

- Added official kernel.org incremental deltas `patch-7.3.9-10.xz` (7.3.9 → 7.3.10) and `patch-7.3.10-11.xz` (7.3.10 → 7.3.11) to `patches/stable/`, recorded in `SHA256SUMS`. `scripts/prepare-kernel.sh` now runs 7.3.6 → 7.3.7 → 7.3.8 → 7.3.9 → 7.3.10 → 7.3.11 and checks `SUBLEVEL = 11`; the version gates in `scripts/analyze-tulip.sh` and `.github/workflows/bughunt-qemu.yml` expect `7.3.11-sdm660+`.
- **Patch 0042 retired**: both SLIMbus fixes it carried (`eff2a564` DMA teardown leak, `c7230296` messaging `txn_lock`) are part of stable 7.3.10. The series is now 42 numbered patches: 0001–0041 plus 0043.
- **Build policy:** kernel artifacts only are built in GitHub Actions. Android ROM/userspace images are not to be built locally or in GitHub Actions; the SDK QEMU mode below is historical evidence only.
- On a fresh `7932d6f4` checkout `scripts/prepare-kernel.sh` applies the whole series; all four DTBs regenerate byte-identical to committed `dtbs/`; `tests/test-tulip-memory.py`, `tests/test-tulip-product.py`, `tests/test-stage-firmware.sh`, `tests/test-boot-diagnostics.sh`, `tests/test-tulip-vendor-dtb.py` and `scripts/check-tulip-storage.sh` pass; `make -s kernelrelease` reports `7.3.11-sdm660+`.
- CI on `f1484f6`: GCC run `51643734371` and Neutron run `51643734501` both **SUCCESS**. Neutron artifacts verified: `sha256sum -c` 11/11 OK, four DTBs byte-identical to `dtbs/`, `scripts/check-tulip-modules.py` 99 modules OK, `scripts/verify-bootimg.py` PASS ×3; built defconfig keeps the config parity gates.
- Current kernel-only rebuilds on `b85edab`: GCC workflow `52945371610` and Neutron workflow `52945371639` both completed successfully. No Android userspace or ROM image was built by these workflows.
- CI history: v24-testing (`eec0dc2`, runs 51584397839 / 51584405394); **v25-testing** (`f1484f6`, runs 51643734371 / 51643734501) published as a GitHub pre-release with 12 assets.
- Repo default branch: `main` merges `mainline-android-port` (including the docs-only handoff commits) so the GitHub landing page shows the current source and docs, while keeping the earlier report commits `6161ddc` / `c3f1464`.

## Landed since 14 December

- **Patch 0031** `ipa: add the downstream rmnet_ipa ioctl interface` (devices: CI green).
- **Patch 0032** `asoc: tas2557 play over ASI1 at the stream word length` (devices: CI green).
- **Patch 0033** `asoc: qcom: qdsp6: add the Q6Voice driver and bindings` (`sound/soc/qcom/qdsp6/q6voice.c`, `q6mvm.c`, `q6cvs.c`, `q6cvp.c`, `q6voice-common.c`, `q6voice-dai.c`, `include/dt-bindings/sound/qcom,q6voice.h`, Kconfig/Makefile, four DT bindings; `CONFIG_SND_SOC_QDSP6_Q6VOICE=m`).
- **Patch 0034** `net: ipa: expect the downlink checksum trailer only where IPA added one` (`IPA_STATUS_MASK_CKSUM_PROCESS` gating).
- **Patch 0035** `net: qualcomm: rmnet: add MAPv3 uplink checksum offload` (`RMNET_FLAGS_EGRESS_MAP_CKSUMV3`, MAPv3 shares the uplink header without MAPv4's complement).
- **Q6Voice module registration**: `q6voice-common`, `q6mvm`, `q6cvs`, `q6cvp`, `q6voice`, `q6voice-dai` added to `android/device/generic/sdm660/tulip/modules.all` and loaded post-fs from `tulip/init.modules.rc`; `scripts/check-tulip-modules.py` reports all 96 Tulip modules match their init load list.
- **Patch 0036** `haptics: full-range rumble` (`strong_magnitude` raw, weak `>>2`, `vmax` scaled by `U16_MAX`; upstream `92236b9f`).
- **Patch 0037** `leds: pattern trigger starts endless` (`data->last_repeat = data->repeat = -1`; upstream `b1ce8a06`).
- **Patch 0038** `asoc: qcom: qdsp6: q6voice follow-ups` (14 upstream commits `6105ce48`..`a2b87f10`: session naming by VSID, LPI MI2S ports, per-path runtime, moving a running call to new ports, TX mute control, constify DAI ops, call recording, voice record pseudo ports/DAIs/routes, codec-less back end; adds `q6mvm`/`q6cvs`/`q6cvp`/`q6voicedai` nodes to `sdm630.dtsi` and the `CS-Voice` + voice record links to the tulip sound card).
- **Patch 0039** `slimbus: WCN3990 Bluetooth SCO audio over the SDM660 SLIMbus` (upstream `86c7a28c`, `e7cc1073`, `d9aef48a`, `89c82ed8`, `d0e8da07`, `dfbca075`, `2948f706`, `3d45a8ac`, `816134aa`, `1fdae05c`, `3b815bcb`, `46d7d406`, `c2c40ed3`, `77e73c16`: qcom-ngd-ctrl NGD base fix, SDM660 slim-ngd + BAM nodes, SLIMBUS_7/8 LPI ports, `wcn3990-slim` codec driver, sm8250 card SLIMbus support; `CONFIG_SND_SOC_WCN3990_SLIM=m`).
- **Patch 0040** `Bluetooth: hci_qca: carry the WCN3990 FM radio packets over HCI Drv` (upstream `210e7fd8`, `3ca95e7c`).
- **Patch 0041** `arm64: dts: tulip: enable the WCN3990 SLIMbus and Bluetooth SCO links` (the upstream whyred hunk `df819b8e` re-derived for tulip, which is the sound card this port boots).
- **SLIMbus module registration**: `snd-soc-wcn3990-slim`, `slimbus`, `slim-qcom-ngd-ctrl` added to `tulip/modules.all` (99 total) and `tulip/init.modules.rc`.
- CI green: `0031` (runs 51488668924/51488674021), `0032` (51491526235/51491531575), `0033` (51495273207/51495278217), `0036`+`0037`+`0038`+`0039` together on commit `80d67df` (51528544256/51528562577), `0040` (51531180492/51531185433), `0041` (51534725539/51534731417).
- **Patch 0042** `slimbus: qcom-ngd-ctrl DMA teardown leak + messaging txn_lock` (upstream `eff2a564`, `c7230296`; landed v24, now retired into stable 7.3.10).
- **Patch 0043** `soc: qcom: add the memshare QMI service and whyred memshare DT` (upstream `a0ee9196`, `9e7057cb`, `c2748408`, `58a86a82`, `c3187f6d`; `CONFIG_QCOM_MEMSHARE_QMI_SERVICE=m`): the modem requests GPS/diag/FTM shared memory over QMI QRTR; `memshare.c` allocates the reserved-memory region per client and assigns it to the requesting VM via `qcom_scm_assign_mem`. whyred gains the `memshare` node and reserved memory; tulip DT is unchanged.
- **Config parity with the friend's known-booting config pair**: `CONFIG_SYSVIPC=y`, `CONFIG_IP6_NF_NAT=y`, `CONFIG_IP6_NF_TARGET_MASQUERADE=y`, `CONFIG_QCOM_MEMSHARE_QMI_SERVICE=m`. `CONFIG_CRYPTO_DEV_QCE` remains off (BROKEN on this base), `CONFIG_TULIP_QSEECOM` stays off pending vendor-userspace evidence.
- **whyred DTBs refreshed** (`sdm636-xiaomi-whyred-shenchao.dtb`, `-tianma.dtb`); all 99 Tulip modules verified in the v24 modules.tar; v24-testing pre-release published at commit `eec0dc2` with CI runs 51584397839 (GCC) / 51584405394 (Neutron).

## Skipped upstream change

- `f6d0c18a` ("net: ipa: Enable checksum offload on the IPA v2.6L modem endpoints") is **not applied**: our `drivers/net/ipa/data/ipa_data-v2.6L.c` deliberately keeps both AP↔modem endpoints at `.checksum = false`; the in-tree comment notes v2.x firmware asserts "Unsupported" on QMAPv3 uplink and plain QMAP downlink carries no trailer, so flipping them would regress IPA bring-up until the modem firmware is validated on hardware.

## Open

- **Android framework boot is not proven.** Older handset logs reached second-stage init, mounted logical volumes and configured USB, but stalled at `vdc keymaster earlyBootEnded`; Keymaster/Gatekeeper aborted and no Zygote or `sys.boot_completed=1` was recorded. The current 7.3.11 image has not been tried on hardware.
- **QSEECom remains experimental and default-off.** Patches `0021`/`0024`/`0025` now implement the synchronous Keymaster listener event/response bridge, including `INCOMPLETE.data` listener routing and a parked app-send. The exact final source passed [run `53143502722`](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/53143502722): ABI checks, pinned preparation, gated object compilation, AArch64 `vmlinux` link and symbol checks. This is not TEE or handset validation. `BLOCKED_ON_LISTENER` reentrancy, authenticated cold trusted-app/common-library loading, modified-descriptor requests, and secure DMA mapping/cache/clock behavior remain unresolved; the product defconfig keeps `CONFIG_TULIP_QSEECOM` unset.
- **Hardware-dependent kernel behavior is unverified:** charger/fuel-gauge and thermal readings, cpufreq/CPR, display scanout/backlight, touch events, GPU secure zap and workload, Wi-Fi association, Bluetooth HCI/SCO/FM and clock/power, audio playback/capture, modem/IPA data, suspend/resume and peripheral operation need a current booting image and device observations. Camera and sensors additionally lack identified hardware graphs/children in the Tulip DT.
- **Entropy remains a boot blocker candidate:** the last handset capture reported `TRNG support not detected` and an `ENODEV` hardware RNG read. The registration change built in CI but has not been retested on the phone.
- QSEECom cold trusted-app image loading still returns `-EOPNOTSUPP`; no authenticated load path is implemented.

[Latest Shenchao serial diagnostic](handoff/tulip-7.3.8/b863606/README.md) · [Neutron build](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49075197195) · [57 passing checks on the same kernel](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49152377259). The QEMU guest used a virtual board and test init. The packed Qualcomm diagnostic keeps the handset eMMC read-only and cannot validate a normal writable Android boot.

[QSEECom kernel tests](handoff/tulip-7.3.8/8972c2e/README.md) historically passed nine isolated ARM64 guest checks for buffer ownership and listener state. Older handoff notes saying the production SCM-to-listener bridge was unimplemented are superseded by patches `0021`/`0024`/`0025` and final gated run [53143502722](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/53143502722), which passed host/ARM32/ARM64 ABI checks, pinned preparation, Neutron object compilation, full AArch64 `vmlinux` link and expected-symbol checks. That is compile/ABI evidence only; TEE and handset behavior remain untested. Cold trusted-app/common-library loading, modified descriptors and the separate `BLOCKED_ON_LISTENER` flow remain fail-closed or unsupported. `CONFIG_TULIP_QSEECOM` remains off.

The Android SDK second-stage QEMU run [52829815521](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/52829815521) is **failed** and historical (no further Android image workflows may be dispatched under the build boundary). Its debug kernel built and physical/logical/mixed first-stage mounts passed. SDK second stage entered with policy enforcing and acknowledged coldboot, but `kdevtmpfs` then emitted **92 AVC denials** (`kernel` writing `device` root); service manager readiness, Zygote and `sys.boot_completed` remained false. See `handoff/tulip-2026-12-31/ANDROID-QEMU-RESULT.md` and `out-qemu/second-stage-result.txt` in CI artifact `qemu-bughunt`. This is QEMU policy/boot diagnostic, not Tulip hardware evidence.

The [previous security and storage review](handoff/tulip-7.3.8/16ad5fe/README.md) covers the 32-bit and 64-bit Xiaomi QSEECom request tests and encrypted crash-file writes on a temporary F2FS snapshot.

[Tulip product changes and packaging](handoff/tulip-7.3.8/be09c0d/README.md) include the sensor registry, protection-domain mapper, modem storage and signed wireless database. QEMU loaded 17 early and 75 additional signed modules and verified multi-block QRTR transfers, a read-only modem storage round trip and Android system UID access to synthetic Keymaster files. A host test confirmed that interrupted uploads preserve the previous file. The phone diagnostic contains only the 17 early modules. The Android device files need a product build and hardware validation.

[Patch 0017](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49073349907) selects the ERM motor on both Tulip panels. [Stock firmware staging](docs/FIRMWARE.md) now checks DSP and trusted app segments, TAS2557 headers and Bluetooth ROM pairs.

Patch 0016 exposes Android USB gadget state. The kernel also supports the legacy memory controller, BFQ, I/O priority, synthetic events and F2FS compression. The full GCC phone build below predates patch 0015. [Targeted GCC and sparse checks](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49013720157) cover patch 0016. The older [bf04c97 images](handoff/tulip-7.3.8/bf04c97/README.md) remain available for comparison.

## Handset update

The last handset capture lasted 234 seconds. The [28632a1 image](handoff/tulip-7.3.8/28632a1/README.md) verified the native SDHCI path. Android mounted the five logical volumes and metadata. The previous generic block denials and repeated qseecomd exits disappeared. The vendor listener wait finished in 79 ms. Keymaster and Gatekeeper then aborted 43 times each. Android waited at `vdc keymaster earlyBootEnded`. No Zygote launch was recorded.

Userdata reported F2FS 0x1499 with casefold and cache reported 0x0499. The earlier kernel lacked Unicode support. The new kernel passed encrypted remounts, key removal and restoration on both guest layouts. A saved `invalid_blkaddr` bit alone allowed read-only mounts of otherwise valid fixtures. Actual block health, encrypted data access, hardware RNG and [security service failures](docs/TULIP_SECURITY.md) remain open. The [latest diagnostic](handoff/tulip-7.3.8/b863606/README.md) has no handset result yet.

### Earlier captures

Two USB serial captures from the retrofit launcher reached Android second-stage init. In the longer capture, the five ext4 mounts completed by 11.02 seconds, second-stage init started at 11.49 seconds and init began waiting for `vdc keymaster earlyBootEnded` at 19.10 seconds. The log still reported missing Keymaster 3.0 and `android.security.maintenance` after 223 seconds. There was no observed Zygote startup.

Both captures show a failed import of `/vendor/etc/init/hw/init.tulip.rc` and a missing default fstab in vold. The [Qualcomm serial candidate](handoff/tulip-7.3.8/bf04c97/README.md#qualcomm-vendor-test) corrects vendor file selection for the reference tree and adapts the eMMC controller path. The installed vendor files and the Keymaster service still require handset validation.

## Recovery layout update

The owner's recovery maps **system, system_ext, product, vendor and odm** through device mapper and labels all five logical in recovery.fstab. Physical GPT names system and vendor also exist. They do not mean vendor should be mounted directly. The new [retrofit candidate](handoff/tulip-7.3.8/bf04c97/README.md) covers these five logical mount points and maps logdump to /metadata read-only. It keeps the kernel and DTB from bf04c97. The older logical candidate omitted three mount points. The mixed candidate assumes physical vendor.

Earlier serial evidence placed LP geometry on the physical system partition. The handset mounted all five logical volumes as ext4. Full backing extents remain unconfirmed. The earlier SDK layout uses system_dlkm in place of odm.

## Which evidence applies

| Input | Verified | Still open |
|---|---|---|
| 7.3.6 handset diagnostic | Serial logs show diagnostic PID 1, eMMC and DRM registration. | Android init on the phone, current kernel hardware behavior. |
| 7.3.8 debug guest `547bc55` | 29 feature checks, three first-stage layouts and Android 16 SDK second-stage init. | The old success result allowed property denials and mixed-version ramdisk fixtures. The log ends at the coldboot wait. |
| 7.3.8 phone kernel `4bc108a` | [GCC](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48958486111), [Neutron](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48958486113), matching panel DTBs and 81 vendor modules. | Real hardware, including IPA and BAM, and installed product compatibility. |
| [Earlier 7.3.8 Shenchao images](handoff/tulip-7.3.8/README.md) | Both candidates packaged and checked. SHA-256 digests are stored with them. | Superseded for this recovery layout by the five-volume retrofit test image. |

The active series is in `patches/`. [Build provenance](docs/UPSTREAM_7.3.md) · [Android init tests](docs/TULIP_ANDROID_FIRST_STAGE.md) · [Product verification](docs/TULIP_DEMO_ROM.md) · [Subsystem evidence](FEATURE_MATRIX.md). The older `out-73/` and 7.3.6 handoff files remain historical fixtures. Current CI takes the guest inputs from the same build.

## Review of the 12 December audit

The supplied audit covers `4bc108a` (file SHA-256 `7d46901807b5d57382fb1603f5792447f535f6cd55b6823cc334bf0476ee6193`). The next two commits already refreshed the handoff. Changes below follow that checkpoint, `8b98693`.

| Finding | Disposition |
|---|---|
| F-01–03 | No proof of package overwrite. The repository requests audio.primary.tulip but contains no implementation. Resolve the providing tree and check the final product graph, installed services and VINTF on an Android builder. A kernel build cannot prove these. |
| F-04–05 | The SDK job builds fresh physical, logical, mixed and SDK inputs. The console checker distinguishes mounts, entry, enforcement, denials, coldboot, service manager, zygote and completion. An explicit entry-only run is diagnostic. |
| F-06–07 | Recovery confirms a logical vendor. The actual LP extents, AVB details and userdata encryption remain unverified. No release was published. Use the complete matching kernel artifact for product validation. |
| F-08–12 | QEMU cannot verify modem, radio firmware selection, Android hardware services or device-specific sysfs labels. Avoid speculative SELinux grants. [Current device evidence](FEATURE_MATRIX.md) |
| F-13 | Both panel trees contain 15 non-overlapping fixed reservations. The framebuffer covers 9,849,600 bytes (4,320 × 2,280) from 0x9d400000. No evidence establishes how much of the larger stock splash region remains live after handoff. The test protects the stated scanout and checks overlap. No memory reservation was changed. |
| F-14 | Tulip requests toolbox for modprobe. The product checker requires the full CI artifact and checks the loader, indexes, load command, release and driver bytes. Runtime loading and binding remain unverified. |
| F-15–16 | The shared health code can select the first supply with a status file. Validate power supply types and actual sysfs names before relying on those readings. Product API, fstab, metadata encryption and compatibility still require installed product evidence. |
| F-17–19 | The status page and build instructions distinguish archived fixtures. Both phone workflows check DT memory. Targeted analysis is manually dispatched. Full schema checks, Coccinelle, a reviewed warning baseline and required branch checks remain open. |

## Local checks

The 16 init tests and 11 product tests passed with both archived fixtures and fresh 7.3.8 packaging using saved guest logs. The memory tests include bad stride, undersized reservation and overlapping region cases. The diagnostic harness and both actual Neutron diagnostic images passed verification. A disposable ext4 vendor image and ramdisk made from the Neutron modules passed all 81 vendor and three early byte comparisons, then rejected a substituted qcom-rng. This exercise did not build a ROM or run the drivers.

## Compiler and source review

To run the focused job, dispatch `build-kernel.yml` on this branch with `analysis_only=true`. The full kernel build remains the default. The job uses `scripts/prepare-kernel.sh` and targets quota2, UID statistics, fsync, panel, DPU, BAM and IPA objects. It requires evidence that sparse checked every selected translation unit. Ubuntu's stock sparse failed Linux 7.3's typeof_unqual probe in [the first analysis](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48976766189), so the workflow builds a pinned sparse revision.

[Pinned sparse](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48977148872) found a global UID hash table used only within one C file. Patch 0015 gives it internal linkage. [The follow-up analysis](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48977411398) passed for all ten selected files with empty diagnostics. This covers a subset of the kernel.

Checkpatch is a separate style report. Across the 15 submitted diffs it reported 17 errors, 32 warnings and 55 checks. Thirteen errors concern missing sign-offs, two concern quota2 indentation and two flag writable UID controls. No sign-offs were fabricated. The [Android common UID driver](https://android.googlesource.com/kernel/common/+/refs/heads/android16-6.12/drivers/misc/uid_sys_stats.c) uses the same modes. Android's [genfs labels](https://android.googlesource.com/platform/system/sepolicy/+/refs/heads/android16-release/private/genfs_contexts) and [system_server policy](https://android.googlesource.com/platform/system/sepolicy/+/refs/heads/android16-release/private/system_server.te) identify the intended caller. Verify those controls in the compiled enforcing policy. The submitted diffs include earlier versions of files changed again later in the series.

## Android boundary

The [Android 16 init source](https://android.googlesource.com/platform/system/core/+/refs/heads/android16-release/init/init.cpp) waits for ro.cold_boot_done=true. The checker requires an explicit already-set or wait-completed message, or a matching property action. The ueventd timing message alone cannot establish that the property service accepted the signal. On the previous SDK log, the denial and later wait were both visible. Avoid treating emulator denials as instructions to relax handset policy.

## Matched QEMU rerun

[Run 48975614594](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48975614594) at `e7b27e7` used 7.3.8 with the IPA series. It precedes the UID linkage fix. All 29 guest checks passed. The three freshly packed physical, logical and mixed fixtures reached their handoffs. The SDK control then failed its required enforcing check.

The SDK contained both /etc/fstab.ranchu and /etc/init/hw/init.ranchu.rc on vendor. The guest used Ranchu hardware with the Tulip first-stage fstab suffix. It mounted all five partitions, switched root, entered enforcing mode at 131.512 s and reached second-stage init at 136.097 s. The earlier default-fstab lookup error disappeared. The log still shows 20 property permission failures. At 234.171 s the property service rejected ro.cold_boot_done, followed by a ueventd timing message. At 391.181 s the last observed init action waited for coldboot. The [log excerpt](docs/TULIP_QEMU_48975614594.txt) includes the result after applying the additional positive acknowledgement check to the saved log.

The next emulator investigation should compare the SDK's actual compiled policy for the init and ueventd property writes with the guest SELinux access decisions. Service manager readiness, a zygote PID and framework completion were all absent from the captured evidence. Keep hardware genfs rules separate from this SDK investigation.
