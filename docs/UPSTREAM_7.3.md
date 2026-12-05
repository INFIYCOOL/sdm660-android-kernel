# Moving to the latest sdm660-mainline kernel (7.3)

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

## Other branches in that repository worth knowing about (not tried)
`setotau/sdm660-7.3-ipa2` and `setotau/qcom-sdm660-7.2.y-ipa2-wip2` (IPA, the modem data path), `qcom-sdm660-7.2.y-ath10k-patches` (Wi-Fi),
`setotau/qcom-sdm660-7.1.y-clover-tas2557-speakers` (TAS2557 amplifier, which tulip also uses), fastrpc work-in-progress branches, `qcom-sdm660-7.2.15` (a 7.2 point release).
