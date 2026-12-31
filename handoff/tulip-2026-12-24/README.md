# Tulip handoff · 24 December 2026 (India time; 25 Dec after midnight)

Repo: https://github.com/INFIYCOOL/sdm660-android-kernel (default branch `main`, active branch `mainline-android-port`)
Backup zip: `/home/infiycool-013/Projects/Codex/backup-tulip-team-2026-12-16.zip`
Backup directory: `/home/infiycool-013/Projects/Codex/backup-tulip-team-2026-12-16/`

Nothing here has booted to the Android homescreen on a handset in this cycle. No image is a verified daily driver. Hardware validation requires the phone and a fresh serial capture.

**Build boundary update (31 December 2026):** kernel artifacts only may be
built in GitHub Actions. Do not build an Android ROM or Android userspace image
locally or in Actions. Historical Android SDK QEMU results may be analyzed and
documented; do not dispatch its Android first-/second-stage image modes.

## What is published

- **v25-testing** (pre-release, latest): Linux `7.3.11-sdm660+`, commit `f1484f6`
  (plus docs-only commits), 12 assets —
  https://github.com/INFIYCOOL/sdm660-android-kernel/releases/tag/v25-testing
  CI green: `51643734371` (GCC), `51643734501` (Neutron).
  Inside: Linux 7.3.11 base (pin `7932d6f404de` + kernel.org deltas 7.3.6 → 7.3.11),
  42 numbered patches (0001–0041 + 0043; 0042 retired because its SLIMbus fixes are
  in stable 7.3.10), patch `0043` memshare QMI service + whyred memshare DT, config
  parity (`CONFIG_SYSVIPC=y`, `CONFIG_IP6_NF_NAT=y`,
  `CONFIG_IP6_NF_TARGET_MASQUERADE=y`, `CONFIG_QCOM_MEMSHARE_QMI_SERVICE=m`),
  regenerated DTBs.
  Artifacts verified for both toolchains: `SHA256SUMS` 11/11 OK, all four DTBs
  byte-identical to `dtbs/`, 99 Tulip modules consistent
  (`scripts/check-tulip-modules.py`), three boot-test images PASS
  `scripts/verify-bootimg.py`, built defconfig gates OK (only compiler-identity
  lines differ between GCC and Neutron configs).
- **v24-testing** (pre-release, previous): Linux `7.3.9-sdm660+`, commit `eec0dc2`, 12 assets.
  CI green: `51584397839` (GCC), `51584405394` (Neutron).
  Inside: patch `0042` (SLIMbus DMA teardown leak + messaging `txn_lock`) and patch `0043`
  (memshare QMI service + whyred memshare DT), config parity (`CONFIG_SYSVIPC=y`,
  `CONFIG_IP6_NF_NAT=y`, `CONFIG_IP6_NF_TARGET_MASQUERADE=y`,
  `CONFIG_QCOM_MEMSHARE_QMI_SERVICE=m`), refreshed whyred DTBs.
  Artifacts verified: SHA256SUMS OK, all four DTBs byte-identical to `dtbs/`,
  99 Tulip modules consistent (`scripts/check-tulip-modules.py`), three boot-test
  images PASS `scripts/verify-bootimg.py`.

## Working base update (reversible)

- Commit `f1484f6` on `mainline-android-port` updates the base from Linux 7.3.9 to
  **7.3.11** while keeping the sdm660-mainline pin `7932d6f404de` (7.3.6):
  - added `patches/stable/patch-7.3.9-10.xz` (`1a55c481...`) and
    `patches/stable/patch-7.3.10-11.xz` (`1271a036...`) to `SHA256SUMS`;
  - `scripts/prepare-kernel.sh` chain is now 7.3.6 → 7.3.11 (`SUBLEVEL = 11`);
  - `scripts/analyze-tulip.sh` and `.github/workflows/bughunt-qemu.yml` gates expect
    `7.3.11-sdm660+`;
  - patch `0042` retired (both SLIMbus fixes are in stable 7.3.10); series is now
    42 numbered patches: 0001–0041 + 0043.
- Verified locally on a fresh 7.3.6 checkout: `prepare-kernel.sh` applies cleanly
  (also on a repeat run), all four DTBs regenerate byte-identical to `dtbs/`,
  memory/product/stage-firmware/boot-diagnostics/vendor-dtb/storage checks pass,
  `make -s kernelrelease` reports `7.3.11-sdm660+`.
- CI on `f1484f6`: GCC run `51643734371` and Neutron run `51643734501` both
  **SUCCEEDED** (2026-12-24 UTC). Artifacts downloaded and verified; published as
  **v25-testing** pre-release with 12 assets.
- **How to revert the base update**: it is one commit on `mainline-android-port`.
  Run `git revert f1484f6` (or reset a private branch to its parent `eec0dc2`).
  `f1484f6` is not a merge and touches no other work. `main` at `ff8875c` only
  merges `mainline-android-port` and adds the two earlier docs commits `6161ddc`
  and `c3f1464`; the pre-update `main` is `6161ddc`.
- **Zip reversibility**: the live zip has been rebuilt as an
  **information/evidence-only** archive (docs, reports, logs, session exports,
  checksums, built configs; no source, patches, scripts, binaries or boot images —
  see `SNAPSHOT-MANIFEST.md` inside and the closing chat message for its final
  size/SHA-256). Previous zips kept beside it:
  `backup-tulip-team-2026-12-16.zip.bak-progress` (1,369 files, 21,945,715 B,
  SHA-256 `7899535afcfeaa2726864a31238288a41d2afb6c0387b57559468b3039fc7a43`),
  `.bak-handoff` (1,367 files, 21,935,618 B,
  SHA-256 `12a8bbb0c3a049dfe830e4f0dbd78c18de90235b26b111e1bfd8867672e5d3d4`),
  `.bak-v24` (22,253,206 B, SHA-256 `e5b0bf03...`); the pre-v24 17,693,278-byte
  zip is at `/tmp/opencode/backup-tulip-team-2026-12-16.zip.old`.

## Latest image and handset capture

- Boot image for the known Shenchao panel unit (from the v25-testing release assets or
  `out/tulip-boot-images/`, refreshed from the verified v25 Neutron artifacts):
  - `boot-tulip-shenchao-test.img` — flash with
    `fastboot flash boot boot-tulip-shenchao-test.img`
  - `boot-tulip-test.img` — generic Tulip DTB test image.
  These are minimal-initramfs test images; they are not an Android ROM.
- Capture command (run from the repo on the Linux host, outside the workspace is fine
  if the repo is reachable):
  ```bash
  bash scripts/capture-tulip-adb-log.sh --serial
  ```
  It waits up to 5 minutes for the Tulip USB serial port (`1d6b:0104`,
  product `SDM636 mainline test`), reads for 200 s and saves a complete snapshot in
  `out/tulip-adb/`. A keyed ADB diagnostic image instead uses
  `bash scripts/capture-tulip-adb-log.sh <bundle-dir>` with `adbkey` in that bundle.
- Send back the saved `out/tulip-adb/tulip-serial-*.log` (or the missing-snapshot
  partial log) so the next boot check can continue.

## Current blocker

The active source now contains a default-off QSEECom candidate (patches
`0021`/`0024`/`0025`). Gated [CI run `52829552851`](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/52829552851)
passed the pinned ABI tests on host, ARM32 and ARM64, the Neutron SCM/driver
object build and full AArch64 `vmlinux` link. The normal defconfig remains off.
Cold trusted-app/common-library loading and modified-descriptor requests still
fail closed, and secure-world mapping/cache/clock behavior has not been verified
on the handset. The production SCM-to-listener transaction exchange is **not
implemented**: `INCOMPLETE`/listener ID is not routed to `/dev/qseecom`, and the
synchronous Keymaster path returns `-EPROTO` with a pinned pending buffer rather
than resuming the call after listener response. This is compile/link evidence,
not a working Keymaster path.

Historical SDK QEMU run `52829815521` passed debug-kernel build and first-stage
mounts, then failed the enforcing/no-AVC gate after 92 `kdevtmpfs` denials on
the device root; service manager, Zygote and boot-completed were not reached.
Per the repository build boundary, do not build Android ROM/userspace images
locally or in GitHub Actions; existing CI results can be analyzed only.

The last handset capture reached Android second-stage init and stalled at
`vdc keymaster earlyBootEnded`; Keymaster and Gatekeeper aborted 43 times each.
Touch registered as `input4` on an earlier image but no touch events or visible
display output were confirmed. QSEECom cold image returns `-EOPNOTSUPP` (heap 27,
feature 15; vendor definitions absent from the reference). Entropy reading returned
`ENODEV` on the older image; patch 0022 (PRNG-EE hwrng) is still unvalidated on
hardware. Charger/fuel gauge, cpufreq/CPR3, tas2557 audio, Q6Voice call audio,
WCN3990 Bluetooth SCO/FM, haptics, LED pattern and memshare modem requests all need
the handset.

## What is in the backup zip (no kernel source tree)

- `HANDOFF.md` / `PORT-PROGRESS.md` at the zip root, plus copies in
  `kernel-dev-2026-12-25/`. `PORT-PROGRESS.md` includes the progress estimate
  and the prioritized list of what remains for a full port.
- `kernel-dev-2026-12-25/` with release notes, `UPSTREAM_7.3.md`,
  `SHA256SUMS`, built defconfig and CI snapshot information (patch diffs are left out
  of the zip per the "no source code" request; they remain in the GitHub repo).
- `ci-green-f1484f6/` once the 7.3.11 CI runs finish (README, Neutron SHA256SUMS,
  built defconfig); `ci-green-eec0dc2/` is already present.
- `sessions/session-1c74d0f1-1122-486a-8957-b4808bb74ed3.md`, the full
  `members/elara-power-thermal` (459 files) and `members/elara-entropy-738` (33 files)
  directories, updated `team/chat`, and the earlier sprint/review/opencode/kernel-dev
  snapshots (junk dirs, zero-byte files and `__pycache__` excluded).
- `README.txt` at the zip root with refresh timestamp and contents summary.
