# Tulip port progress and what is left

Snapshot: 25 December 2026 (IST; 24 December UTC). Repo:
https://github.com/INFIYCOOL/sdm660-android-kernel · active branch
`mainline-android-port` · default branch `main` (merged to `d6574d3`).

**Nothing here has been validated to boot to the Android homescreen on the
handset in this cycle. No image is a verified daily driver.** Percentages below
are rough planning estimates, not measurements.

## Where things stand

- **Latest published release: v24-testing** (pre-release), Linux
  `7.3.9-sdm660+`, commit `eec0dc2` on `mainline-android-port`, 12 assets:
  `Image.gz`, `Image.gz-dtb-tulip`, four DTBs (`tulip`, `tulip-shenchao`,
  `whyred-shenchao`, `whyred-tianma`), `modules.tar`,
  `sdm660_android_defconfig.built`, `SHA256SUMS`, `boot-tulip-test.img`,
  `boot-tulip-shenchao-test.img`, `boot-whyred-test.img`.
  CI green: GCC run `51584397839`, Neutron run `51584405394`.
  Verified: SHA256SUMS OK, all DTBs byte-identical to `dtbs/`, all 99 Tulip
  modules consistent with `modules.tar` and init load list, three boot images
  PASS `verify-bootimg.py`.
- **7.3.11 base update committed but not released yet**: commit `f1484f6` on
  `mainline-android-port` (parent `eec0dc2`) updates stable from 7.3.9 to
  **7.3.11** on the same sdm660-mainline `7932d6f404de` (7.3.6) pin by adding
  official kernel.org deltas `patch-7.3.9-10.xz` and `patch-7.3.10-11.xz`.
  Patch `0042` (SLIMbus) was retired because both fixes are in stable 7.3.10;
  the series is now 42 numbered patches (0001–0041 + 0043). Verified locally:
  prepare applies cleanly (also on a repeat run), all four DTBs regenerate
  byte-identical to `dtbs/`, memory/product/stage-firmware/boot-diagnostics/
  vendor-dtb/storage checks pass, `make -s kernelrelease` is
  `7.3.11-sdm660+`.
  CI on `f1484f6`: GCC run `51643734371`, Neutron run `51643734501` — both were
  still in progress when this snapshot was written. No `v25-testing` release yet.
- **Handset boot state (last capture, older than current release):** reached
  Android second-stage init, mounted five logical volumes and metadata, then
  stalled at `vdc keymaster earlyBootEnded`; Keymaster and Gatekeeper aborted
  43 times each; no Zygote launch. Touch registered as `input4` on an earlier
  image, but no touch events or visible display output were confirmed. The
  user reports the friend's 7.3.11 kernel boots with working touch; we have not
  independently verified that on our images. QSEECom cold image returns
  `-EOPNOTSUPP` (heap 27, feature 15; vendor definitions absent from the
  reference). Entropy read returned `ENODEV` on the older image; patch 0022
  (PRNG-EE hwrng) is unvalidated on hardware.
- **Backup zip at time of writing:** updated with handoff/info docs, no new
  source or patch files. Before this `PORT-PROGRESS.md` was added it had 1,367
  files, 21,935,618 bytes, SHA-256
  `12a8bbb0c3a049dfe830e4f0dbd78c18de90235b26b111e1bfd8867672e5d3d4`.
  The pre-handoff zip (with the requested session export and member dirs) is
  preserved at `backup-tulip-team-2026-12-16.zip.bak-v24`: 22,253,206 bytes,
  SHA-256 `e5b0bf03dda3c27b91597cde61f3f79c7f0ce1a73bbc212f90795e00a9b62b5b`.
  The pre-v24 zip is at `/tmp/opencode/backup-tulip-team-2026-12-16.zip.old`
  (17,693,278 bytes). Adding this document changes the live zip's file count,
  size and SHA-256; the final values are in the closing chat message.

## Completion estimate (rough planning numbers)

| Area | Estimate | Basis |
|---|---|---|
| Linux 7.3.11 base update + patch series | ~95% | Code committed/pushed; local checks pass; GCC + Neutron CI runs in flight; `v25-testing` not yet published |
| Kernel driver coverage for Tulip | ~85% | Drivers/config build for display/touch/storage/IPA/Q6Voice/audio/WCN3990/sensors/charger/cpufreq etc.; most lack handset validation |
| Android boot chain (kernel → second-stage init) | ~65–70% | Reaches second-stage init and mounts logical volumes; blocked by Keymaster/Gatekeeper/QSEECom/entropy before Zygote |
| Handset hardware validation on current images | ~10–15% | Only older serial evidence (eMMC, USB, DRM binding, input4 registration); current images untested on hardware |
| **Full port (homescreen + working touch/data/calls)** | **~40–50%** | Estimate; dominated by secure services, entropy, display/touch and whole-system validation below |

## What is left, in priority order

1. **Fresh handset serial capture with the latest image** (the immediate blocker
   to knowing anything new):
   - Flash `boot-tulip-shenchao-test.img` (Shenchao panel unit; generic
     `boot-tulip-test.img` also exists): `fastboot flash boot boot-tulip-shenchao-test.img`
   - Capture: `bash scripts/capture-tulip-adb-log.sh --serial` (saves a full
     snapshot in `out/tulip-adb/tulip-serial-*.log`; waits up to 5 minutes for
     the USB serial port, reads up to 200 s). Keyed ADB diagnostic images use
     `bash scripts/capture-tulip-adb-log.sh <bundle-dir>` with `adbkey`.
   - These are minimal-initramfs kernel test images, not an Android ROM.
2. **Unblock Android second-stage init / Keymaster-Gatekeeper stall:**
   - QSEECom legacy `/dev/qseecom` listener transport, trusted-app loading and
     secure call path for vendor Keymaster/Gatekeeper HALs; missing vendor
     definitions for heap 27 and feature 15; cold image staging currently ends
     in `-EOPNOTSUPP`. `CONFIG_TULIP_QSEECOM` stays off pending evidence;
     `CONFIG_QCOM_QSEECOM=y` is on.
   - Hardware entropy for Android `prng_seeder`: validate patch 0022 (register
     PRNG-EE as hwrng) or another real entropy source; prior log showed
     `ENODEV` from the seeder and qcom-rng reporting no TRNG for `qcom,prng-ee`.
   - Vold/init/userdata: previous logs showed missing default fstab / failed
     `init.tulip.rc` import paths and F2FS casefold/encryption issues already
     partly addressed; recheck these against the next log with SELinux enforcing.
3. **Display and touch on the phone:**
   - Shenchao E7T panel support (patch 0007), DPU initial rate (0006), PM660L
     backlight string-detection recovery (0009). DSI bound and `msmdrmfb`
     registered, but no visible output is confirmed.
   - NT36672A touch registers as `input4`, but no touch events confirmed. Since
     the friend's tree reportedly shows working touch and its `novatek-nvt-ts.c`,
     `dsi_host.c`, `dsi_phy_14nm.c` match ours, compare the userspace/boot
     recipe first; our `panel-novatek-nt36672a.c` differs (Shenchao E7T support),
     as do `qcom_scm.c` and `qcom-rng.c` (PRNG-EE `.hwrng_support = true`).
4. **First framework boot:**
   - Zygote, SystemUI and launcher/homescreen; never observed yet.
   - An Android ROM/product build with our kernel + modules is still needed:
     this repository has device-tree source and test images only; the QEMU
     Android second-stage tests are emulator evidence, not a phone ROM.
   - Android 16/AOSP compatibility (product API, fstab/metadata encryption,
     SELinux policy, vendor init) remains unverified on the phone.
5. **Hardware feature bring-up and validation (all need the handset):**
   - Mobile data: IPA v2.6L (patches 0013/0014), rmnet_ipa ioctl (0031),
     downlink checksum trailer fix (0034), MAPv3 uplink offload (0035);
     `f6d0c18a` modem-endpoint checksum-on deliberately skipped. QMI data
     registration and actual packet flow unverified.
   - Modem shared memory: patch 0043 MEMSHARE QMI service
     (`qcom_memshare.ko`, `CONFIG_QCOM_MEMSHARE_QMI_SERVICE=m`) for GPS/diag/FTM
     requests; whyred DT gains nodes, tulip DT unchanged; no modem request seen.
   - Calls/voice/audio: Q6Voice (0033 + 0038 follow-ups; six modules),
     TAS2557 ASI1 playback (0032), WCN3990 SLIMbus SCO (0039/0041), speaker,
     headphone, microphone; physical playback/recording/call audio untested.
   - Charger/fuel gauge/thermal and cpufreq/CPR3: charger and RRADC/cpufreq/CPR3
     built-in, health HAL/thermal protection/actual charging readings still
     untested; no battery/PMIC hardware evidence yet.
   - Radio: WCN3990 Wi-Fi association/board/MAC persistence; Bluetooth
     connections, SCO and FM radio over HCI Drv (0040); all untested on phone.
   - Sensors (QEMU registered manager + five IIO drivers; physical discovery
     and Android HAL unverified), GPS, camera, fingerprint, infrared, GPU
     acceleration (a530 firmware diagnostic loaded pm4/pfp but no workload),
     haptics (0017/0036, registered as input5 on an old boot), LED pattern
     (0037), SD card, buttons.
6. **Release and housekeeping once 7.3.11 CI finishes:**
   - If both CI runs pass: publish `v25-testing` pre-release at `f1484f6`
     (12 standard assets), update release notes/provenance/CI IDs, and refresh
     this snapshot/zip if wanted. If CI fails: fix forward in a new commit or
     revert `f1484f6`; do not describe 7.3.11 as verified until green.
   - Linux 7.4.0 (upstream sdm660-mainline default branch, released 24 Dec) was
     offered but deferred; 7.3.11 stable was chosen to match the friend's
     reportedly booting tree.

## Reversibility

- **Source base update**: single commit `f1484f6` on `mainline-android-port`
  (parent `eec0dc2`, the v24 state). `git revert f1484f6` restores the 7.3.9
  base and the 43-patch v24 series; no history was rewritten or force-pushed. The
  `main` branch merge `d6574d3` only merges the port branch and docs.
- **Docs**: commit `1bc3c71` and the follow-up commit adding this file contain
  documentation only, no kernel source changes.
- **Zip**: previous versions kept alongside the live zip as
  `backup-tulip-team-2026-12-16.zip.bak-v24` (22,253,206 B) and the pre-v24
  `.old` copy under `/tmp/opencode` (17,693,278 B); the directory
  `backup-tulip-team-2026-12-16/` is the source for rebuilding the zip.
