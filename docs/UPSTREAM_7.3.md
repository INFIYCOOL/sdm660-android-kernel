# Tulip kernel update, 24 December 2026

## Linux 7.3.11 base update (24 December 2026)

The stable base moved from 7.3.9 to **7.3.11** while staying on the pinned sdm660-mainline
`7932d6f404de` (7.3.6). Two more official kernel.org incremental deltas were added to
`patches/stable/` and recorded in `SHA256SUMS` (`sha256sum -c` passes; hashes match
kernel.org's incremental sums):

| Delta | SHA-256 | Size |
|---|---|---|
| `patch-7.3.9-10.xz` | `1a55c4819aab58b0dc07c1db5f2962f8a0c8ce009dae945064b1bd6252040a50` | 382,420 B |
| `patch-7.3.10-11.xz` | `1271a036fd88a3afdc3fd4fbeadddba02f04117e2cb3b0046d470a0d59e2ba4f` | 124,504 B |

`scripts/prepare-kernel.sh` now applies 7.3.6 → 7.3.7 → 7.3.8 → 7.3.9 → 7.3.10 → 7.3.11
and checks `SUBLEVEL = 11`. The `7.3.11-sdm660+` gates in
`scripts/analyze-tulip.sh` and `.github/workflows/bughunt-qemu.yml` were updated.

- **Patch 0042 retired**: the SLIMbus `qcom-ngd-ctrl` DMA teardown leak fix
  (`eff2a564`, upstream `177918ccb90a`) and the `messaging` `txn_lock` fix
  (`c7230296`, upstream `f71224d54dde`) are both part of stable 7.3.10
  (`patch-7.3.9-10.xz`). Our 0042 patch became identical to the stable hunks and no
  longer applies; the series is now 0001–0041 plus 0043 (42 patches).
- **Patch 0043** (`soc: qcom: add the memshare QMI service and whyred memshare DT`)
  still applies unchanged on 7.3.11.
- DTB check on the prepared 7.3.11 tree: `sdm636-xiaomi-tulip`,
  `sdm636-xiaomi-tulip-shenchao`, `sdm636-xiaomi-whyred-shenchao` and
  `sdm636-xiaomi-whyred-tianma` regenerate byte-identical to the committed `dtbs/`,
  so no refresh was needed.
- Local checks pass on the prepared tree: `tests/test-tulip-memory.py`,
  `tests/test-tulip-product.py`, `tests/test-stage-firmware.sh`,
  `tests/test-boot-diagnostics.sh`, `tests/test-tulip-vendor-dtb.py` and
  `scripts/check-tulip-storage.sh`. `make -s kernelrelease` reports
  `7.3.11-sdm660+`; `scripts/check-tulip-modules.py` on the v24 modules.tar still
  reports all 99 Tulip modules consistent (config unchanged).
- CI on commit `f1484f6`: build-kernel run `51643734371` (GCC) and
  build-kernel-neutron run `51643734501` (Neutron) both **SUCCEEDED**. Neutron
  artifacts verified: `sha256sum -c` 11/11 OK, all four DTBs byte-identical to
  `dtbs/`, `scripts/check-tulip-modules.py` 99 modules OK, `scripts/verify-bootimg.py`
  PASS ×3 (Tulip, Tulip Shenchao, whyred with expected IDs), built defconfig keeps
  the config parity gates. Published as **v25-testing** pre-release (12 assets):
  https://github.com/INFIYCOOL/sdm660-android-kernel/releases/tag/v25-testing

## Port additions 0031-0035

- **0031** `ipa: add the downstream rmnet_ipa ioctl interface`: brings in the vendor data
  stack's rmnet_ipa ioctl ABI (`drivers/net/ipa/ipa_rmnet_ioctl.c`) on top of the IPA
  modem netdev. `CONFIG_QCOM_IPA_RMNET_IOCTL=y`.
- **0032** `asoc: tas2557 play over ASI1 at the stream word length`: the tas2557 codec
  and the tulip/jasmine DTS now route playback over `ASI1` / `Primary MI2S Playback`.
  The whyred-common hunk was dropped (our `sdm636-xiaomi-whyred-common.dtsi` has no
  tas2557 node).
- **0033** `asoc: qcom: qdsp6: add the Q6Voice driver and bindings`: port of upstream
  `bf5a027` + `24e1c0c`. Adds `q6voice.c`, `q6voice-common.c`, `q6voice-dai.c`,
  `q6mvm.c`, `q6cvs.c`, `q6cvp.c`, `include/dt-bindings/sound/qcom,q6voice.h`, the
  Kconfig/Makefile entries and three YAML bindings. `CONFIG_SND_SOC_QDSP6_Q6VOICE=m`.
- **0034** `net: ipa: expect the downlink checksum trailer only where IPA added one`
  (upstream `5510edea`): gate the trailer reservation on `IPA_STATUS_MASK_CKSUM_PROCESS`
  for IPA v2.x and copy the trailer out with the data.
- **0035** `net: qualcomm: rmnet: add MAPv3 uplink checksum offload` (upstream `1e3f92d0`):
  `RMNET_FLAGS_EGRESS_MAP_CKSUMV3` plus the complement flag for the MAPv3 uplink header.
- **Skipped**: upstream `f6d0c18a` (enable checksum offload on the v2.6L modem endpoints).
  Our `ipa_data-v2.6L.c` deliberately keeps both AP↔modem endpoints at `.checksum = false`;
  the in-tree comment records that v2.x firmware asserts "Unsupported" on checksummed
  QMAP uplink, and plain QMAP downlink carries no trailer. Revisit only with handset
  firmware validation.
- **Q6Voice module registration** (commit `5952965`): the six Q6Voice modules are in
  `tulip/modules.all` and `tulip/init.modules.rc`; `scripts/check-tulip-modules.py`
  reports all 96 modules consistent with their init load list.

# Tulip kernel update, 12 December 2026

The current base is [SDM660 7932d6f404de](https://github.com/sdm660-mainline/linux/commit/7932d6f404dee758d47fd428c8ea7867b3202fb6). This updates ath10k feature support, ADSP power votes and SMP2P reset handling on the 7.3.6 tree. Linux 7.3.8 is the stable release selected for this port. The kernel.org mainline release at the time of the check was 7.4-rc6.

Use `bash scripts/prepare-kernel.sh linux` in a checkout with a fresh kernel directory. It verifies the compressed [kernel.org incremental updates](https://cdn.kernel.org/pub/linux/kernel/v7.x/incr/sha256sums.asc) and applies 7.3.6 → 7.3.7 → 7.3.8. The small Bluetooth patches in `patches/stable/` rebase the SDM660 short-event check onto the upstream lock cleanup path. The intermediate Bluetooth file was compared byte for byte with v7.3.8. All changes are prepared in a private Git index before updating the worktree. The numbered patch directories alone contain only the port changes.

Patch 0013 imports the combined [19 IPA and BAM changes](https://github.com/sdm660-mainline/linux/compare/25e4aa79ba51fdf368c8102c853775943d08199c...3d7a92628d3543179a0f65e4a967fb5708add8eb) from the SDM660 IPA development branch. Patch 0014 enables the two nodes for both Tulip panels. The vendor tree specifies v2.6L, AP and microcontroller stream IDs 0x19c0 and 0x19c2, and IRQs 333 and 432. Its interrupt driver explicitly requests the rising edge for the IPA interrupt. The mainline driver uses an IOMMU mapping for its tables. Validation on a live modem remains open. [Vendor resources](https://github.com/INFIYCOOL/android_kernel_xiaomi_sdm660_419/blob/889ecda6e9bd0ba709ef31521b9715602dbaa9c2/arch/arm64/boot/dts/vendor/qcom/sdm660.dtsi#L1554) · [Vendor interrupt driver](https://github.com/INFIYCOOL/android_kernel_xiaomi_sdm660_419/blob/889ecda6e9bd0ba709ef31521b9715602dbaa9c2/drivers/platform/msm/ipa/ipa_v2/ipa_interrupts.c)

Patch 0015 gives the UID hash table internal linkage after sparse flagged its global declaration. It changes neither the proc interface nor the locking.

Use only the numbered root `patches/` files after the stable updates. The `series-7.3/` directory is a compatibility mirror of those 15 patches. Its files were byte-identical on 12 December. Applying both directories would duplicate changes. `scripts/check-series.sh` probes a raw upstream reference and omits the stable updates. For this exact release use the pinned preparer.

## Original 7.3.6 migration record

Upstream: github.com/sdm660-mainline/linux. Branch naming changed: the new branch is `sdm660-7.3.y` (earlier ones were `qcom-sdm660-X.Y.y`).
`sdm660-7.3.y` = Linux 7.3.6, tip 0118400a8373373d698f86f4a123f190d423a7ca (2026-11-19). Our pinned base was `qcom-sdm660-7.2.y` at 5690ded61 (7.2.3).
Checked by applying and reading only; nothing built.

## Result
- Our seven kernel patches apply to 7.3.6 in order, after one rebase: `0002-misc-add-uid_sys_stats` failed only on context in drivers/misc/Kconfig and Makefile (7.3 added the issei driver at the end of both). The rebased 0002 is in series-7.3/. Patches 0001, 0003 to 0007 apply unchanged.
- The original series still applies to the pinned 7.2.3 commit (regression check), so switching back is possible.
- `fixes/bump-to-7.3.patch` changes `revision=` in scripts/prepare-kernel.sh and replaces patches/0002 with the rebased version. It applies to the branch tip 84779d0. Use `scripts/check-series.sh <branch-or-sha> [patch_dir]` for the next upgrade.

## Defconfig on 7.3.6 (host-resolved with gcc; kconfig tool only, no kernel build)
1116 options requested; 4 do not take effect:
- SHADOW_CALL_STACK: needs clang, so expected under gcc; should resolve with Neutron.
- QCOM_GSBI, CRYPTO_DEV_QCE, CRYPTO_DEV_QCOM_RNG: not present as selectable options in 7.3.6 (renamed, removed or new dependencies). Not boot-critical; the hardware RNG module is worth a look for Android entropy.
Our own options (xt_quota2, uid_sys_stats, QRTR, DRM_MSM built in, nt36672a panel) all resolve.

## Upstream device-tree changes between the 7.2.y and 7.3.y SDM630/636/660 files
Small: the PM660 haptics node drops the `qcom,spmi-haptics` fallback compatible; sdm630.dtsi changes the fastrpc VMIDs; the clover common dtsi gains an SMB1351 charger. The tulip and whyred dts files are unchanged upstream, so our LK-id, ramoops and Shenchao patches still stand on their own.

## After you rebase
- Refresh dtbs/, and re-run scripts/select-modules.py against the 7.3 build: the module set and file names can differ from 7.2.
- Re-verify the Neutron clang build and the QEMU harness on the new base.

## Development branches recorded at the original migration
`setotau/sdm660-7.3-ipa2` and `setotau/qcom-sdm660-7.2.y-ipa2-wip2` (IPA, the modem data path), `qcom-sdm660-7.2.y-ath10k-patches` (Wi-Fi),
`setotau/qcom-sdm660-7.1.y-clover-tas2557-speakers` (TAS2557 amplifier, which tulip also uses), fastrpc work-in-progress branches, `qcom-sdm660-7.2.15` (a 7.2 point release).

## Linux 7.3.9 available (not yet integrated)

2026-12-19: Linux 7.3.9 (published 2026-12-14) is now integrated. The delta `patch-7.3.9.xz` (7.3.8 -> 7.3.9, SHA-256 `d46074599e26a35fcf8b7490d3cb80b4206720061851f24d2eb5a619b61265f2`, matching kernel.org's signed incremental sums) is in `patches/stable/` and recorded in `SHA256SUMS` (`sha256sum -c` passes). An earlier saved copy of this file was not the kernel.org delta (5187 files with `SUBLEVEL = 0` context instead of 503 files against 7.3.8); it was replaced after a CI failure showed the mismatch. Patch files are now cross-checked against the official incremental sums, not just their own recorded hash. `scripts/prepare-kernel.sh` now applies 7.3.6 → 7.3.7 → 7.3.8 → 7.3.9, and the `7.3.8-sdm660+` gates in `scripts/analyze-tulip.sh` and `.github/workflows/bughunt-qemu.yml` were updated to `7.3.9-sdm660+`.

- msft rebase re-verified, not redone: the full chain `msft-before → 7.3.6-7 → 7.3.7-8 → 7.3.9 → msft-after` applies cleanly in a private index on the pinned base. 7.3.9 does rework `msft_vendor_evt` (moves `hci_dev_lock` to the top, `return` becomes `goto unlock`), but `msft-after` still lands on matching context; no content conflict.
- 7.3.9 also carries the SDM660 camera-CSI fix in `drivers/clk/qcom/mmcc-sdm660.c` (`csiphy_ahb2crif_clk.hwcg_reg` 0x8a004 → 0x2308, matching `mdss_ahb_clk`). Useful for the camera bring-up.
- CI build-kernel run `50450099664` on `3ea1c1f` passed with GCC (prepare, build kernel/DTBs/modules, boot image pack and early transport check). The four produced DTBs byte-match the committed `dtbs/`, so no refresh was needed. `scripts/select-modules.py` re-run against the 7.3.9 build output is still pending.

## ashmem port added (2026-12-18)

Patches `0018-staging-android-add-ashmem-driver.patch` and `0019-mm-memfd-ashmem-ioctl-shim.patch` port the ashmem driver plus the memfd ioctl shim from user-why-red's android_kernel_xiaomi_sdm660_73 (commits 61106e1a, a2531fc1, 60b527ec; original author Santhosh, attributed in each file header). Both apply to and reverse from the pinned base `7932d6f4` cleanly in series order (verified with git apply / git apply --reverse in a scratch checkout of the exact pin). `configs/sdm660_android_defconfig` gains `CONFIG_ASHMEM=y` and `CONFIG_MEMFD_ASHMEM_SHIM=y` (STAGING already =y; SHMEM and MEMFD_CREATE dependencies exist at the pin). This follows the port-status report's #2 recommendation. Not built: a full kernel compile still needs the CI/build-host path; the pair is CI-gated and the kernelrelease remains 7.3.8-sdm660+.

# v23-testing port set (24 December 2026)

Patches 0036-0041 bring our tree to the SDM660-specific tail of user-why-red's
`sdm660-7.3.y` as of `f1544490` (excluding the v7.3.11 stable merge, which we do not
take because the base stays pinned to 7.3.9):

- 0036 haptics full-range rumble (`92236b9f`), 0037 ledtrig-pattern endless repeat (`b1ce8a06`).
- 0038 Q6Voice follow-ups `6105ce48`..`a2b87f10` (14 commits) plus tulip voice DAI links.
- 0039 WCN3990 SLIMbus SCO audio (`86c7a28c`, `e7cc1073`, `d9aef48a`, `89c82ed8`,
  `d0e8da07`, `dfbca075`, `2948f706`, `3d45a8ac`, `816134aa`, `1fdae05c`, `3b815bcb`,
  `46d7d406`, `c2c40ed3`, `77e73c16`); `CONFIG_SND_SOC_WCN3990_SLIM=m` lives in
  `configs/sdm660_android_defconfig`.
- 0040 WCN3990 FM radio over HCI Drv (`210e7fd8`, `3ca95e7c`).
- 0041 tulip SLIMbus + Bluetooth SCO DAI links (re-derived from `df819b8e`; whyred-only upstream).

Not ported after that reference point: `f1544490` is the "San-Kernel" rename, not ported.
The two SLIMbus fixes (`eff2a564`, `c7230296`) were queued as 0042, then arrived through
stable 7.3.10, so the patch was retired on the 7.3.11 update above. `f6d0c18a` (IPA v2.6L
endpoint checksum on) remains skipped.
