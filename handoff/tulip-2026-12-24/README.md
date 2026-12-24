# Tulip handoff · 24 December 2026 (India time; 25 Dec after midnight)

Repo: https://github.com/INFIYCOOL/sdm660-android-kernel (default branch `main`, active branch `mainline-android-port`)
Backup zip: `/home/infiycool-013/Projects/Codex/backup-tulip-team-2026-12-16.zip`
Backup directory: `/home/infiycool-013/Projects/Codex/backup-tulip-team-2026-12-16/`

Nothing here has booted to the Android homescreen on a handset in this cycle. No image is a verified daily driver. Hardware validation requires the phone and a fresh serial capture.

## What is published

- **v24-testing** (pre-release): Linux `7.3.9-sdm660+`, commit `eec0dc2`, 12 assets.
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
- CI on `f1484f6`: GCC run `51643734371`, Neutron run `51643734501` (in progress at
  the time of writing). A `v25-testing` pre-release is not published yet.
- **How to revert the base update**: it is one commit on `mainline-android-port`.
  Run `git revert f1484f6` (or reset a private branch to its parent `eec0dc2`).
  `f1484f6` is not a merge and touches no other work. `main` at `ff8875c` only
  merges `mainline-android-port` and adds the two earlier docs commits `6161ddc`
  and `c3f1464`; the pre-update `main` is `6161ddc`.
- **Zip reversibility**: the previous 22,253,206-byte zip (with the requested
  session export and member dirs) is preserved as
  `/home/infiycool-013/Projects/Codex/backup-tulip-team-2026-12-16.zip.bak-v24`
  before this handoff rebuild. The pre-v24 17,693,278-byte zip from before the
  session update is preserved as `/tmp/opencode/backup-tulip-team-2026-12-16.zip.old`.

## Latest image and handset capture

- Boot image for the known Shenchao panel unit (from v24-testing release assets or
  `out/tulip-boot-images/`):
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
