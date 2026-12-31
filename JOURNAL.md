# Journal (append newest at the bottom; a new chat should read this first)

See [current kernel status and audit response](CURRENT_STATUS.md) for the active branch.

## Original project state
- Target devices: tulip (Redmi Note 6 Pro) first, whyred (Redmi Note 5 Pro) second
- Kernel base: github.com/sdm660-mainline/linux, branch qcom-sdm660-7.2.y
- Current phase: 1-2 (config + DTB verified; no hardware test yet)
- Repo: https://github.com/INFIYOP/sdm660-android-kernel (GitHub connector was read-only; kit uploaded manually)

## Decisions
- D001: Mainline port only, no backport of downstream 4.19.
- D002: Android userspace is generic/open (Mesa, minigbm, drm_hwcomposer); reuse only firmware blobs.
- D003: Vulkan work is DROPPED (2026-11-22). Adreno 509 is a5xx: 32-bit GPU VA blocks Vulkan 1.2
  (bufferDeviceAddress), DP4A and subgroup-size control block 1.3, tile local read blocks 1.4, and the
  SPIR-V->a5xx compiler (libllvm-glnext) is closed. Mesa turnip is a6xx+. No path to >1.1 exists, so
  effort goes to the mainline Android bring-up instead. Freedreno OpenGL is the graphics path.

## Log
- (date): Research done, plan written, Phase 0 kit created.
- 2026-11-22: Cloned sdm660-mainline/linux qcom-sdm660-7.2.y (Linux 7.2.3). tulip + whyred dts already exist. Built tulip/whyred DTBs cleanly. Created sdm660_android_defconfig by merging sdm660_defconfig + AOSP android-base (6.12) + fragment; fixed 3 config gotchas (see FINDINGS.md). Full Image build NOT run (1-core sandbox); added build-kernel.yml for GitHub Actions. Boot image params left to be read from the user's stock boot.img. Next: run 00-backup-partitions.sh, push repo + workflow, get CI Image, `fastboot boot` test on tulip.
- 2026-11-22 (later): Handled Android-required features missing from mainline 7.2 (see PORTING.md). Ported xt_quota2 (+LOG) and uid_sys_stats from the 4.19 tree; wrote fsync counter for task_io_accounting. All three compile cleanly against 7.2.3 and apply cleanly to a clean checkout (patches 0001-0003). Alternatives: ashmem->memfd, cpufreq_times->eBPF, dm-default-key->plain FBE. Workflow and build script now apply the patches. Still NOT built as a full Image, NOT run on hardware. Next: CI build, backups, fastboot boot test.
- 2026-11-22 (build session): Full Image + modules build done for the first time, on a 4-core box.
  Installed gcc-aarch64-linux-gnu/flex/bison/bc/libssl-dev/libelf-dev/dtc, then zstd+kmod (needed
  for modules_install: CONFIG_MODULE_COMPRESS_ZSTD). Cloned qcom-sdm660-7.2.y @ 5690ded61 (7.2.3).
  Patches 0001-0003 applied cleanly (45 insertions / 7 files). All 36 fragment options verified =y.
  Image.gz 13,443,377 bytes; DTBs 58610 / 56786 / 56786 (identical to the kit's prebuilt ones);
  688 modules, vermagic "7.2.3-sdm660+ SMP preempt mod_unload modversions aarch64". 0 errors, 0 warnings.
  Found and fixed two kit bugs: build-kernel.yml built/uploaded no modules although 532 options are =m
  (ipa, fastrpc, cpufreq-hw, qrtr, ath10k_snoc, q6v5_pas), and its apt list was missing zstd+kmod.
  Released as v7.2.3-sdm660-r1. STILL NOT BOOTED. boot.img still blocked on stock boot.img params.

## 2026-11-23 - Android tree, module split, release review
- Release v7.2.3-sdm660-r1 reviewed: SHA256SUMS fetched; DTB from the release is byte-identical to the one built here.
- Boot-critical drivers (eMMC, USB, display, panel, clocks, pinctrl) are built in, so the ramdisk needs no modules.
- Needed modules (enabled DT nodes via of: aliases + modules.dep): tulip 78, whyred 68. Too big for the 64 MB boot partition,
  so all go to /vendor/lib/modules and are loaded by init.modules.rc (modprobe).
- Every enabled tulip/whyred DT node has a driver (built-in or module); leftovers are child nodes of other drivers.
- whyred mainline dts enables no sound card/codec: audio on whyred needs new dts work; tulip has it.
- Mainline tulip/whyred DTBs have no qcom,msm-id/board-id, so LK may reject an appended-DTB boot image. BLOCKED on stock boot.img.
- Android device tree source added at android/device/generic/sdm660 (derived from aospm/android_device_generic_sdm845). Source only, never built.
- Added scripts/stage-firmware.sh + docs/FIRMWARE.md, and shared/bin/start_remoteprocs.sh.
- Compile agent (OpenHands) ran docs/OPENHANDS_TASKS.md: merge done; bash -n 7/7; py_compile 4/4; shellcheck 0 errors
  (1 mksh false positive + notes); fetch-prebuilt-kernel.sh 5/5 sha256, 83 modules, 181,681,771 B uncompressed;
  select-modules re-run identical for tulip and docs/dt-coverage (whyred same 68 names, order only);
  CI guard for modules.all added and tested both ways; checkpatch 0001 2E/12W, 0002 0E/6W, 0003 clean;
  make W=1 0 compile diagnostics, 16 kernel-doc warnings in xt_quota2.c; tests/test-stage-firmware.sh added, PASS, in CI.
  Details: docs/COMPILE-AGENT-REPORT.md. Nothing booted; AOSP build not attempted.

## 2026-11-23 - v7: bootloader ids, test boot images
- User's stock boot.img parsed (36,368,384 B, 52 DTBs). E7T = tulip: msm-id 0x159 0x00, board-id 0x40008 0x00.
  E7S = whyred: board-id 0x30008 0x00 0x10008 0x00. pmic-id copied verbatim. E7T/E7S mapping is an
  inference from Xiaomi model numbers - verify with getprop ro.product.model.
- Patch 0004 applied cleanly; DTBs rebuilt (tulip 58,733, whyred 56,933) and each reports the stock ids.
- Added scripts/make-bootimg.sh + boot-tulip-test.img / boot-whyred-test.img (header v0, page 4096,
  kernel 0x8000, ramdisk 0x1000000). Ramdisk is a minimal static init, NOT postmarketOS: it only proves
  LK accepted the DTB and the kernel reached userspace.
- Fixed kernel-doc in patch 0001 (16 warnings -> 0) and regenerated the patch; code sections of
  xt_quota2.o identical, only .debug_info +2 B, so Image.gz is unchanged and shipped unchanged.
- Added a dependency preflight to fetch-prebuilt-kernel.sh (fails before downloading).
- CI builds both boot images and checksums them.

## 2026-11-24 - v9: Neutron Clang build
- Neutron tag 06092026 / clang 24.0.0git via antman. Build with LLVM=1 in a fresh clone
  (/workspace/kbuild/linux-clang) so the GCC tree stayed intact.
- CC_IS_CLANG=y, LD_IS_LLD=y, AS_IS_LLVM=y, SHADOW_CALL_STACK=y, LTO_NONE=y.
- 0 warnings, 0 errors; W=1 on xt_quota2/uid_sys_stats/fs/sync also 0.
- Image.gz 13,240,624 B (GCC 13,443,377). 688 modules; select-modules output identical
  to the committed modules.all (78 tulip, 68 whyred).
- Both boot images PASS verify-bootimg.py with the stock msm-id/board-id.
- v9 archive referenced scripts/verify-bootimg.py but did not ship it; wrote it (pure
  Python FDT parse, no dtc dependency).
- Neutron installer needs zstd and bsdtar on the host; kernel build needs flex/bison/bc.

## 2026-11-25 - v10: pstore-readable first-boot test
- Patch 0005: tulip ramoops moved to the stock layout (0xa0000000, 4 MB, console 2 MB,
  pmsg 2 MB, no dmesg records) so a 4.19 kernel can read the mainline log after a warm
  reboot. whyred already had this layout; its DTBs hash identically to v9.
- Test init rewritten: mkdir+mount /dev /proc /sys first (the old one mounted into
  non-existent dirs, so /dev/console never opened), log to kmsg+console+tty0, print
  /proc/version and /proc/cmdline, 60 s countdown, warm restart (POWER_OFF_AT_END to opt out).
- make-bootimg.sh default cmdline adds ignore_loglevel panic=5.
- Added docs/FIRST_BOOT_TEST.md.
- Build: Neutron Clang 06092026 (clang 24.0.0git), LLVM=1, fresh clone, patches 0001-0005.
  0 warnings/0 errors, Image.gz 13,240,704 B, 688 modules, tulip DTB f9e2fe80 (changed),
  whyred DTBs identical to v9. Both boot images PASS verify-bootimg.py.
- CI: build-kernel 45538355221 (GCC) and build-kernel-neutron 45538359182 (clang, success).
- Published v10-testing as a pre-release.

## 2026-12-03 - v11: three ways to get the log off the phone
- Merged mainline-android-port (3 commits, ff to 7626956): uid_sys_stats locking fixes
  (re-lookup instead of cached pointer, bucket-walk in uid_remove_write, GFP_ATOMIC in the
  exit probe); both workflows cross-compile the init for aarch64 and check readelf
  (the GCC workflow had been building an x86-64 init); init reports eMMC partition labels.
- v11 init: CDC-ACM gadget 1d6b:0104 (kernel log to /dev/ttyGS0 every 10 s), SD-card log
  (type SD only, vfat/exfat, mainline-boot.log), on-screen error summary, 180 s countdown.
- Fixed 3 -Wformat-truncation warnings with explicit precision; -Wall -Wextra clean.
- Build: Neutron 06092026, 0 warnings, Image.gz 13,240,312 B, 688 modules, DTBs identical
  to v10 (no DTS change), boot images 13,639,680 B, both PASS verify-bootimg.
- CI: clang 47027761773 success; GCC 47027757652 run on the same commit.
- Published v11-testing as a pre-release.

## 2026-12-03 - v12: QEMU bug hunt, pinned source, three fixes
- Merged the 5-commit series (eef3268): uid_sys_stats snapshot_lock, xt_quota2 flags,
  QRTR built in, pinned kernel 5690ded61 with idempotent patch application, packed-image
  verification (--dtb/--test-init/--exact-ids), Android bring-up (backlight, labels, audio,
  fstab.logical, genfscon, transactional firmware staging).
- Applied fixes/0006: /system/bin/sh shebang, permissive SELinux stays default (opt-in
  TULIP_SELINUX_ENFORCING), non-zero brightness never scales to 0.
- Added the QEMU harness (tests/qemu, configs/debug-qemu.fragment, bughunt-qemu.yml).
- First QEMU run: empty log - the sdm660 defconfig has no PL011, so the guest was blind.
  Added SERIAL_AMBA_PL011(_CONSOLE) + earlycon and an empty-log guard.
- Second run: kernel clean, init 13 PASS / 0 FAIL, but judged failed on kmemleak's
  "detector initialized" banner; narrowed the pattern to "unreferenced object"/"BUG: memory leak".
- Build: 0 warnings, Image.gz 13,253,791 B, 688 modules, modules.tar 147,435,520 B
  (smaller: QRTR is built in now), DTBs unchanged, boot images PASS the new checks.
- CI: clang 47074478362 and GCC 47074472339 success.

## 2026-12-05 - v14: Linux 7.3.6 and the Shenchao panel
- The phone booted v12 (7.2.3): userspace at 1.9 s, eMMC HS400, DPU/DSI/GPU, USB ADB. Logs show
  mdss_mdp.panel=nt36672a_e7t_shenchao -> the unit is Shenchao, v12 shipped Tianma init.
- Merged 680047d..84779d0 (ADB diagnostic image, Shenchao panel 0007, DPU initial rate 0006,
  eMMC numbering 0008, bounded USB transfers, QEMU hardening).
- Moved the base to sdm660-7.3.y 0118400a (Linux 7.3.6); 0002 rebased for drivers/misc/issei;
  scripts/check-series.sh verifies all 8 patches in ~30 s.
- 7.3 config fallout: QCE is BROKEN, GSBI needs ARM (both unselectable on arm64);
  CRYPTO_DEV_QCOM_RNG -> HW_RANDOM_QCOM=m; haptics module is qcom-pmi8998-haptics.
- Build: 0 warnings, Image.gz 13,826,748 B, 801 modules, modules.tar 159,498,240 B,
  3 boot images incl. boot-tulip-shenchao-test.img, all PASS the packed-image checks.
- CI on 7.3.6: clang 47475770597, GCC 47475767830, QEMU 47475736111 all green; QEMU 19 PASS.
- Release v14-testing (pre-release).

## 12 December 2026 · Tulip 7.3.8

[Current images, build IDs and boot milestones](handoff/tulip-7.3.8/README.md) · [Changes since 65f0092](handoff/tulip-2026-12-11/kernel-progress.md)

Both compilers passed after refreshing the two Tulip DTBs. The debug guest passed all 29 checks and three partition layouts. The Android 16 SDK reached second-stage init under enforcing SELinux and then reported a coldboot property denial. The two Shenchao images remain handset-untested. Scope remains emulator only.

## 21 December 2026 · TZ listener transport, suspended transactions, cold staging

Three kernel-side QSEECom pieces landed on `mainline-android-port`, each
verified by the `bughunt-qemu` QSEECom gate (CI only, no local kernel build):

- **TZ listener transport** (`0024`, gate 50717749421): register,
  deregister, response and continue-blocked SCM calls using the invoke IDs
  recovered from the vendor `qseecomi.h` and documented in
  [TZ_LISTENER_IDS](docs/TZ_LISTENER_IDS.md). The driver routes the listener
  ioctls through the listener map helper; blocking commands bypass the
  per-file lock so one file can receive and respond concurrently.
- **Suspended-transaction completion** (`0025`, gate 50723900010): the
  blocked send's TZ buffer is retained (fail closed) and released only after
  the listener response handler and a confirmed continue-blocked call.
- **Cold image staging** (gate 50728481383): a cold LOAD miss copies the
  supplied DMA-BUF once under exporter synchronization and parses only the
  private snapshot under a provisional 4 MiB budget. Framing success still
  returns `-EOPNOTSUPP`: no authenticated library transport yet.

Host evidence: ABI test 5/5 PASS, listener map fixture (gcc/clang,
native/compat) PASS, cold image fixture PASS. Remaining QSEECom paths need
vendor definitions not in the reference (heap 27, feature 15). Handset boot,
Keymaster/Gatekeeper HAL aborts and entropy `ENODEV` still need the phone.
## 24 December 2026 · v22-testing: Q6Voice, IPA checksum offload, Q6Voice module registration

**Q6Voice call audio driver**

Patch 0033 ports the Q6Voice driver (`bf5a027`, `24e1c0c`) from user-why-red's sdm660-7.3.y.
Six kernel modules are built: `q6voice-common`, `q6mvm`, `q6cvs`, `q6cvp`, `q6voice`, `q6voice-dai`.
`CONFIG_SND_SOC_QDSP6_Q6VOICE=m` (modular, matches the QDSP6 stack).
DT bindings for q6mvm, q6cvp and q6voice-dais landed. CI green: runs 51495273207, 51495278217.

**IPA checksum offload**

- Patch 0034 (`5510edea`): expect the MAP downlink checksum trailer only on frames where
  `IPA_STATUS_MASK_CKSUM_PROCESS` is set in the status word. IPA v2.x only appends
  the trailer to packets the checksum engine touched; unconditional reservation caused
  short-packet drops and trailer truncation in `ipa_endpoint_status_parse`.
- Patch 0035 (`1e3f92d0`): rmnet MAPv3 uplink checksum offload. IPA v2.x uses MAPv3
  rather than MAPv4; only difference is MAPv3 does not complement the transport
  checksum before the hardware. Added `RMNET_FLAGS_EGRESS_MAP_CKSUMV3` so userspace
  can enable it on a per-port basis.
- Commit `f6d0c18a` ("Enable checksum offload on IPA v2.6L modem endpoints") is
  **not applied**: our `drivers/net/ipa/data/ipa_data-v2.6L.c` keeps both AP↔modem
  endpoints at `.checksum = false` with an in-tree comment noting v2.x firmware
  asserts "Unsupported" on checksummed QMAP uplink. Enabling checksum on those
  endpoints awaits handset firmware validation.

**Q6Voice module registration**

The six Q6Voice modules were absent from the initramfs load list — they would have built
but never loaded at boot. Commit 5952965 registers `q6voice-common q6mvm q6cvs q6cvp
q6voice q6voice-dai` in `tulip/modules.all` (now 96 modules total) and inserts them
in `tulip/init.modules.rc` between q6asm and fastrpc. `scripts/check-tulip-modules.py`
reports all 96 Tulip vendor modules match their init load list. CI green:
run 51499641319 (neutron). Represents 5952965.

**Scope**

Modules.tar and defconfig built with Neutron Clang. Both compilers verified on
patches 0031–0033. Call audio, modem data, charging and battery remain unvalidated
on the physical handset. QSEECom cold image returns `-EOPNOTSUPP` (heap 27, feature 15;
no vendor definitions in the reference).

## 2026-12-24 (later) - v23-testing: haptics/LED fixes, Q6Voice follow-ups, WCN3990 SLIMbus SCO, FM over HCI Drv

Ported the rest of what user-why-red's `sdm660-7.3.y` added after the 0033 Q6Voice
import, and packaged it as numbered patches 0036-0041:

- 0036/0037: upstream `92236b9f` (pmi8998-haptics full-range rumble) and `b1ce8a06`
  (ledtrig-pattern starts endless).
- 0038: 14 Q6Voice follow-ups `6105ce48`..`a2b87f10`. Three hunks needed re-deriving
  against our tree because upstream had intermediate Q6Voice commits we never imported
  (`6105ce48`, `81072cb5`, `d1141670`, `a13920d8`, `9aa27891`, `6b7ede24`, `fe3e8a8a`,
  `bd02b282`, `3cad1f5e`, `be20b539`, `384561da`, `241f94bd`, `6779aa8d`, `a2b87f10`).
  `a2b87f10` applied by hand (context had `return ret` where upstream had moved the
  running-call re-route). The `q6mvm`/`q6cvs`/`q6cvp`/`q6voicedai` DT nodes went
  into shared `sdm630.dtsi`; the CS-Voice / voice-record links went into the tulip
  sound card because our whyred-common.dtsi has no `&sound` node.
- 0039: WCN3990 SLIMbus SCO stack (`86c7a28c`, `e7cc1073`, `d9aef48a`, `89c82ed8`,
  `d0e8da07`, `dfbca075`, `2948f706`, `3d45a8ac`, `816134aa`, `1fdae05c`, `3b815bcb`,
  `46d7d406`, `c2c40ed3`, `77e73c16`). All applied cleanly once the Q6Voice follow-ups
  were in place; `dfbca075`/`3d45a8ac`/`3b815bcb` were context-drift failures without 0038.
  `CONFIG_SND_SOC_WCN3990_SLIM=m` folded into configs; `snd-soc-wcn3990-slim`, `slimbus`,
  `slim-qcom-ngd-ctrl` added to tulip modules.all (99) and init.modules.rc.
- 0040: `210e7fd8`+`3ca95e7c`, WCN3990 FM radio packets carried over HCI Drv (no config change).
- 0041: `df819b8e` re-derived for tulip: `&slim_qca`/`&slimbam_qca` enabled with the
  `wcn3990_ifd`/`wcn3990_slim` devices and the slim7 playback/capture DAI links.
- DTBs refreshed: tulip and tulip-shenchao rebuilt and copied to `dtbs/`, Shenchao vendor
  DTB regenerated, `tests/test-tulip-memory.py` and `tests/test-tulip-product.py` OK.

CI green: 51528544256/51528562577 (0038/0039), 51531180492/51531185433 (0040),
51534725539/51534731417 (0041). Artifacts verified: `sha256sum -c` 11/11 OK,
DTBs byte-identical to `dtbs/`, `check-tulip-modules.py` 99 modules OK,
`verify-bootimg.py` PASS on all three test images, built defconfig has
`CONFIG_SND_SOC_WCN3990_SLIM=m` and `CONFIG_SND_SOC_QDSP6_Q6VOICE=m`.
Published v23-testing pre-release from run 51534731417.

## 2026-12-24 (later) · v24-testing, backup refresh, Linux 7.3.11 base

- **Patch 0043 — MEMSHARE QMI service** (`a0ee9196`, `9e7057cb`, `c2748408`, `58a86a82`, `c3187f6d`): `drivers/soc/qcom/memshare.c`, `memshare_qmi_msg.c/.h`, DT binding, whyred `memshare` node + reserved memory; `qcom_memshare.ko` with `CONFIG_QCOM_MEMSHARE_QMI_SERVICE=m`. The modem requests GPS/diag/FTM shared memory over QMI QRTR, the driver allocates the reserved region and assigns it to the requesting VM via `qcom_scm_assign_mem`. tulip DT unchanged.
- **Config parity** with the friend's `sdm660_defconfig` + `sdm660-android.config`: `CONFIG_SYSVIPC=y`, `CONFIG_IP6_NF_NAT=y`, `CONFIG_IP6_NF_TARGET_MASQUERADE=y`, `CONFIG_QCOM_MEMSHARE_QMI_SERVICE=m`. `CONFIG_CRYPTO_DEV_QCE` stays off (BROKEN on 7.3.x); `CONFIG_TULIP_QSEECOM` stays off.
- **whyred DTBs refreshed**. CI green on `eec0dc2`: 51584397839 (GCC), 51584405394 (Neutron). Published **v24-testing** pre-release with 12 assets; verified SHA256SUMS, DTBs byte-identical to `dtbs/`, all 99 Tulip modules consistent, all three boot-test images PASS `verify-bootimg.py`.
- **Backup zip refreshed** (`Projects/Codex/backup-tulip-team-2026-12-16.zip`, 1,361 files, 22,253,206 B, SHA-256 `e5b0bf03dda3c27b91597cde61f3f79c7f0ce1a73bbc212f90795e00a9b62b5b`): added the requested session export `sessions/session-1c74d0f1-1122-486a-8957-b4808bb74ed3.md`, full `elara-power-thermal` (459 files) and `elara-entropy-738` (33 files) member dirs, updated `team/chat`, added `kernel-dev-2026-12-24/` (43 patches + v24 notes + UPSTREAM_7.3) and `ci-green-eec0dc2/` (built defconfig + sums); junk exclusions kept; `testzip()` clean and every entry byte-compared.
- **Default branch `main`** merged `mainline-android-port` at `ff8875c` (preserving the two earlier docs commits `6161ddc`, `c3f1464`) and was pushed, so GitHub's landing branch shows the current source.
- **Base updated to Linux 7.3.11** (`f1484f6`): added official kernel.org deltas `patch-7.3.9-10.xz` (`1a55c4819aab58b0dc07c1db5f2962f8a0c8ce009dae945064b1bd6252040a50`, 382,420 B) and `patch-7.3.10-11.xz` (`1271a036fd88a3afdc3fd4fbeadddba02f04117e2cb3b0046d470a0d59e2ba4f`, 124,504 B) to `patches/stable/` + `SHA256SUMS`; `prepare-kernel.sh` chain is now 7.3.6 → 7.3.11 (`SUBLEVEL = 11`); gates in `analyze-tulip.sh` and `bughunt-qemu.yml` updated to `7.3.11-sdm660+`.
- **Patch 0042 retired**: both SLIMbus fixes (`177918ccb90a` DMA teardown leak, `f71224d54dde` messaging `txn_lock`) are in stable 7.3.10, making the patch redundant. After removing it `prepare-kernel.sh` applies cleanly on a fresh `7932d6f4` checkout; series is 42 patches (0001–0041 + 0043).
- **Verification on 7.3.11**: all four DTBs regenerate byte-identical to `dtbs/`; `tests/test-tulip-memory.py`, `tests/test-tulip-product.py`, `tests/test-stage-firmware.sh`, `tests/test-boot-diagnostics.sh`, `tests/test-tulip-vendor-dtb.py` and `scripts/check-tulip-storage.sh` pass; `make -s kernelrelease` gives `7.3.11-sdm660+`.
- CI on `f1484f6`: 51643734371 (GCC) and 51643734501 (Neutron) both SUCCEEDED. Neutron artifacts verified: `sha256sum -c` 11/11 OK, four DTBs byte-identical to `dtbs/`, `check-tulip-modules.py` 99 modules OK, `verify-bootimg.py` PASS ×3; GCC artifacts checksum-verified. Published **v25-testing** pre-release with 12 assets: https://github.com/INFIYCOOL/sdm660-android-kernel/releases/tag/v25-testing
- Handoff docs updated (`handoff/tulip-2026-12-24/README.md`, `PORT-PROGRESS.md`) with the green CI results, v25-testing publication, and the refreshed information-only backup zip contents (no source code in the zip); release notes v22–v25 added under `docs/` (`RELEASE-NOTES-v22-testing.md` … `-v25-testing.md`). GCC artifacts also fully verified (SHA256SUMS 11/11, DTBs byte-identical, 99 modules, boot images PASS ×3, config gates OK). Default branch `main` merged `mainline-android-port` docs.
- Handset boot still blocked at `vdc keymaster earlyBootEnded`; touch events and visible display remain unconfirmed.

## 2026-12-31 · build boundary and QEMU/QSEE review

- Added a repository rule: build kernel artifacts only in GitHub Actions; no
  workstation kernel build and no Android ROM/userspace image build locally or
  in Actions. Preserved the user's Android SDK QEMU run as historical evidence
  only; no Android-image workflow was dispatched after this rule was set.
- QSEECom gated workflow `52829552851` succeeded (host, ARM32 and ARM64 ABI;
  Neutron SCM/driver objects; full `vmlinux`; linked symbol checks). Review
  confirms this is not runtime readiness: the SCM `INCOMPLETE` listener ID is
  not routed to the registered `/dev/qseecom` listener, and the synchronous
  Keymaster path returns `-EPROTO` while retaining pending data. The candidate
  remains default-off. Authenticated cold app/common-library load,
  modified-descriptor calls, cache/secure ownership and phone HALs remain open.
- Existing Android SDK QEMU run `52829815521` completed **failure**: debug
  kernel, kernel guest and three first-stage mount layouts passed; second-stage
  enforcing guest had 92 repeated `kdevtmpfs` AVC denials writing the devtmpfs
  root, then did not reach service-manager-ready, Zygote or boot-complete.
  Exact evidence is in `handoff/tulip-2026-12-31/ANDROID-QEMU-RESULT.md` and the
  seven-day `qemu-bughunt` CI artifact. This is not a physical-device result.
- Kernel-only rebuilds from `b85edab`: Neutron `52945371639` succeeded; GCC
  `52945371610` was in progress when logged. No source-code fix is claimed by
  these docs-only updates.

## 2026-12-31 · QSEE parked-transaction audit

- Re-audited patches `0024`/`0025` against the pinned Xiaomi 4.19 `qseecom.c`
  and `TZ_LISTENER_IDS.md`. Patch `0024`'s continue helper forwards a listener
  ID where the ABI expects an app/session ID; patch `0025` separately invokes
  continue after the listener-response call succeeds. The vendor uses continue
  for `BLOCKED_ON_LISTENER`; its `INCOMPLETE` response path synchronizes the
  listener window, wakes the listener, accepts its response and processes the
  resulting SCM response (which can be another `INCOMPLETE`).
- A safe listener bridge still needs one transaction owner across the parked
  send, receive/response, cancellation, SCM errors and buffer lifetime. The
  attempted source edit was discarded after review found the canceled/error
  path could wake the sender without confirmed secure-world release. The
  shipped config remains default-off; no kernel was built locally.
- Updated `docs/TULIP_SECURITY.md` to call out the specific ABI mismatch and
  the remaining ownership/synchronization requirements. Build/link run
  `52829552851` remains compile evidence only.
