# v25-testing release notes (beta)

Kernel: **7.3.11-sdm660+** · branch `mainline-android-port` · source commit `f1484f6` (plus docs-only commits after it)

No image here is a verified daily driver. Nothing in this repository has booted to the Android homescreen on a physical handset in this cycle; handset validation is still required.

## Changes since v24-testing

- **Base updated from Linux 7.3.9 to 7.3.11** while keeping the sdm660-mainline pin `7932d6f404de` (7.3.6). Two official kernel.org incremental deltas were added to `patches/stable/` and recorded in `SHA256SUMS`:
  - `patch-7.3.9-10.xz` (7.3.9 → 7.3.10) — SHA-256 `1a55c4819aab58b0dc07c1db5f2962f8a0c8ce009dae945064b1bd6252040a50`, 382,420 B
  - `patch-7.3.10-11.xz` (7.3.10 → 7.3.11) — SHA-256 `1271a036fd88a3afdc3fd4fbeadddba02f04117e2cb3b0046d470a0d59e2ba4f`, 124,504 B
- `scripts/prepare-kernel.sh` now applies 7.3.6 → 7.3.7 → 7.3.8 → 7.3.9 → 7.3.10 → 7.3.11 (`SUBLEVEL = 11`); release gates in `scripts/analyze-tulip.sh` and `.github/workflows/bughunt-qemu.yml` expect `7.3.11-sdm660+`.
- **Patch 0042 retired**: its two SLIMbus fixes (`eff2a564` qcom-ngd-ctrl DMA teardown leak, `c7230296` messaging `txn_lock`) are already included in stable 7.3.10 (`patch-7.3.9-10.xz`). The numbered series is now 0001–0041 plus 0043 (42 patches). Patch 0043 (memshare QMI service) still applies unchanged.
- Repo housekeeping: default branch `main` merges `mainline-android-port` so the GitHub landing page shows the current source and docs.

## CI evidence (both green)

- `f1484f6` GCC: build-kernel run **`51643734371`** — **SUCCESS**
- `f1484f6` Neutron Clang: build-kernel-neutron run **`51643734501`** — **SUCCESS**

Run URLs: https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/51643734371 and https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/51643734501

## Verification

- Neutron artifacts for `f1484f6`: `sha256sum -c SHA256SUMS` — **11/11 OK**.
- All four DTBs (`sdm636-xiaomi-tulip.dtb`, `sdm636-xiaomi-tulip-shenchao.dtb`, `sdm636-xiaomi-whyred-shenchao.dtb`, `sdm636-xiaomi-whyred-tianma.dtb`) are **byte-identical** to `dtbs/` in the repo; the 7.3.11 tree regenerated them unchanged.
- `scripts/check-tulip-modules.py modules.tar` — **PASS**: `7.3.11-sdm660+: all 99 Tulip vendor modules, their hard dependencies and init load list match`.
- `scripts/verify-bootimg.py` — **PASS ×3**:
  - `boot-tulip-test.img`: page 4096, msm-id `0x159 0`, board-id `0x40008 0`, model "Xiaomi Redmi Note 6 Pro"
  - `boot-tulip-shenchao-test.img`: page 4096, msm-id `0x159 0`, board-id `0x40008 0`, model "Xiaomi Redmi Note 6 Pro"
  - `boot-whyred-test.img`: page 4096, msm-id `0x159 0`, board-id `0x30008 0 0x10008 0`, model "Xiaomi Redmi Note 5 Pro (Tianma)"
- Built defconfig (Neutron) keeps `CONFIG_SYSVIPC=y`, `CONFIG_IP6_NF_NAT=y`, `CONFIG_IP6_NF_TARGET_MASQUERADE=y`, `CONFIG_QCOM_MEMSHARE_QMI_SERVICE=m`, `CONFIG_ARM_QCOM_CPUFREQ_HW=y`, `CONFIG_QCOM_CPR3=y`, `CONFIG_QCOM_SPMI_RRADC=y`, `CONFIG_SND_SOC_WCN3990_SLIM=m`, `CONFIG_QCOM_QSEECOM=y`, `CONFIG_QRTR=y`, `CONFIG_QRTR_SMD=y`, `CONFIG_CPUSETS_V1=y`, `CONFIG_DM_VERITY_FEC=y`, `CONFIG_USERFAULTFD=y`; `CONFIG_TULIP_QSEECOM` remains off, `CONFIG_CRYPTO_DEV_QCE` cannot be enabled on this base and `CONFIG_CRYPTO_DEV_QCOM_RNG` is not defined.
- `modules.tar` release path: `lib/modules/7.3.11-sdm660+/`; includes `qcom_memshare.ko.zst`, `snd-soc-wcn3990-slim.ko.zst`, `slimbus.ko.zst`, `slim-qcom-ngd-ctrl.ko.zst` and the Q6Voice/AudioReach modules (`q6voice.ko.zst`, `q6voice-common.ko.zst`, `q6voice-dai.ko.zst`, `q6mvm.ko.zst`, `q6core.ko.zst`, etc.).
- GCC artifacts: `sha256sum -c SHA256SUMS` — **11/11 OK**; all four DTBs byte-identical to `dtbs/`; `check-tulip-modules.py` 99 modules OK; `verify-bootimg.py` PASS ×3; built defconfig passes the same config gates (the only diff vs the Neutron defconfig is the compiler/assembler/linker version block).

## Assets (12)

`Image.gz`, `Image.gz-dtb-tulip`, `sdm636-xiaomi-tulip.dtb`, `sdm636-xiaomi-tulip-shenchao.dtb`, `sdm636-xiaomi-whyred-shenchao.dtb`, `sdm636-xiaomi-whyred-tianma.dtb`, `modules.tar`, `sdm660_android_defconfig.built`, `SHA256SUMS`, `boot-tulip-test.img`, `boot-tulip-shenchao-test.img`, `boot-whyred-test.img`.

Flash the known Shenchao-panel Tulip test image with:

```bash
fastboot flash boot boot-tulip-shenchao-test.img
```

These are minimal-initramfs kernel test images, not an Android ROM. To capture a fresh handset log on the Linux host:

```bash
bash scripts/capture-tulip-adb-log.sh --serial
```

## Still open

Handset validation only: Keymaster/Gatekeeper (`vdc keymaster earlyBootEnded` stall), entropy (`ENODEV` on old image; patch 0022 PRNG-EE unvalidated), QSEECom cold image (`-EOPNOTSUPP`, heap 27 / feature 15 vendor definitions missing), touch events and visible display on tulip, charger/fuel gauge, cpufreq/CPR3, tas2557 playback, Q6Voice call audio, WCN3990 Bluetooth SCO and FM radio, haptics, LED pattern trigger, memshare modem requests, IPA data registration.
