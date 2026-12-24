# v24-testing release notes (beta)

Kernel: **7.3.9-sdm660+** · branch `mainline-android-port` · head `eec0dc2`

No image here is a verified daily driver. Nothing in this repository has booted to the Android homescreen on a physical handset in this cycle; handset validation is still required.

## Changes since v23-testing

| Patch | Subject | Upstream source |
|---|---|---|
| 0042 | slimbus: qcom-ngd-ctrl DMA teardown leak + messaging txn_lock | `eff2a564`, `c7230296` |
| 0043 | soc: qcom: add the memshare QMI service and whyred memshare DT | `a0ee9196`, `9e7057cb`, `c2748408`, `58a86a82`, `c3187f6d` |

- **MEMSHARE QMI service** (`qcom_memshare.ko`, `CONFIG_QCOM_MEMSHARE_QMI_SERVICE=m`): the modem requests GPS/diag/FTM shared memory over QMI QRTR; the driver allocates the reserved-memory region per client and assigns it to the requesting VM via `qcom_scm_assign_mem`. whyred gains the `memshare` node and reserved-memory regions; tulip DT is unchanged.
- **Config parity with the known-booting friend tree** (`sdm660_defconfig` + `sdm660-android.config`): `CONFIG_SYSVIPC=y`, `CONFIG_IP6_NF_NAT=y`, `CONFIG_IP6_NF_TARGET_MASQUERADE=y`, `CONFIG_QCOM_MEMSHARE_QMI_SERVICE=m`. `CONFIG_CRYPTO_DEV_QCE` is still marked BROKEN on this 7.3.9 pin and stays off. `CONFIG_TULIP_QSEECOM` stays off pending vendor-userspace evidence.
- **whyred DTBs refreshed** (`sdm636-xiaomi-whyred-shenchao.dtb`, `sdm636-xiaomi-whyred-tianma.dtb`).

## CI evidence

- `0042` (`95f3d48`): 51546974019 (GCC), 51546981247 (Neutron) green
- `0043` + config (`eec0dc2`): 51584397839 (GCC), 51584405394 (Neutron) green

## Verification

- Neutron artifacts for `eec0dc2`: `sha256sum -c SHA256SUMS` all 11 assets OK.
- Built defconfig: `CONFIG_SYSVIPC=y`, `CONFIG_IP6_NF_NAT=y`, `CONFIG_IP6_NF_TARGET_MASQUERADE=y`, `CONFIG_QCOM_MEMSHARE_QMI_SERVICE=m`, `CONFIG_QCOM_QMI_HELPERS=m`, `CONFIG_QCOM_SCM=y`.
- DTBs in this release are byte-identical to `dtbs/` in the repo (tulip, tulip-shenchao, whyred-shenchao, whyred-tianma).
- `scripts/check-tulip-modules.py modules.tar`: all 99 Tulip vendor modules, hard dependencies and init load list match.
- `scripts/verify-bootimg.py`: `boot-tulip-test.img` PASS (msm 0x159, board 0x40008), `boot-tulip-shenchao-test.img` PASS, `boot-whyred-test.img` PASS.
- `modules.tar` includes `qcom_memshare.ko.zst`, `snd-soc-wcn3990-slim.ko.zst`, `slimbus.ko.zst`, `slim-qcom-ngd-ctrl.ko.zst` and the six `q6*.ko.zst`.

## Still open

Handset validation only: Keymaster/Gatekeeper (`vdc keymaster earlyBootEnded` stall), entropy (`ENODEV` on old image; patch 0022 PRNG-EE unvalidated), QSEECom cold image (`-EOPNOTSUPP`, heap 27 / feature 15 vendor definitions missing), touch events and visible display on tulip, charger/fuel gauge, cpufreq/CPR3, tas2557 playback, Q6Voice call audio, WCN3990 Bluetooth SCO and FM radio, haptics, LED pattern trigger.
