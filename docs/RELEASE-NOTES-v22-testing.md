# v22-testing release notes (beta)

Kernel: **7.3.9-sdm660+** · branch `mainline-android-port` · head `e5e99cb` (release built from `5952965` + docs)

No image here is a verified daily driver. Nothing in this repository has booted on a physical handset in this cycle; handset validation of charger, cpufreq, tas2557 audio and Q6Voice call audio is still required.

## Changes since v21-testing

| Patch | Subject | Upstream source |
|---|---|---|
| 0031 | ipa: add the downstream rmnet_ipa ioctl interface | vendor 4.19 `rmnet_ipa` ABI |
| 0032 | asoc: tas2557 play over ASI1 at the stream word length | vendor codec/DTS rework |
| 0033 | asoc: qcom: qdsp6: add the Q6Voice driver and bindings | `bf5a027`, `24e1c0c` (user-why-red sdm660-7.3.y) |
| 0034 | net: ipa: expect the downlink checksum trailer only where IPA added one | `5510edea` |
| 0035 | net: qualcomm: rmnet: add MAPv3 uplink checksum offload | `1e3f92d0` |

- **Q6Voice** (`CONFIG_SND_SOC_QDSP6_Q6VOICE=m`): `q6voice`, `q6voice-common`, `q6voice-dai`, `q6mvm`, `q6cvs`, `q6cvp`; these six modules are now registered in `tulip/modules.all` and `tulip/init.modules.rc` (commit `5952965`).
- **IPA checksum offload**: downlink trailer is only consumed where `IPA_STATUS_MASK_CKSUM_PROCESS` is set; rmnet gained `RMNET_FLAGS_EGRESS_MAP_CKSUMV3` for MAPv3 uplink offload.
- **Skipped upstream**: `f6d0c18a` (enable checksum offload on IPA v2.6L AP↔modem endpoints) is intentionally not applied. `drivers/net/ipa/data/ipa_data-v2.6L.c` keeps both endpoints at `.checksum = false`: the in-tree comment records that v2.x firmware asserts "Unsupported" on checksummed QMAP uplink and plain QMAP downlink carries no trailer. Revisit with handset firmware validation.

## CI evidence

- `0031`: 51488668924 (GCC), 51488674021 (Neutron) green
- `0032`: 51491526235 (GCC), 51491531575 (Neutron) green
- `0033`: 51495273207 (GCC), 51495278217 (Neutron) green
- `0034`/`0035`: 51496575842 (Neutron) green; 51496570255 (GCC) in progress at publish time
- `5952965` (Q6Voice module registration + docs base): 51499636194 (GCC), 51499641319 (Neutron) green

## Verification

- `scripts/check-tulip-modules.py modules.tar`: 7.3.9-sdm660+, all 96 Tulip vendor modules, hard dependencies and init load list match.
- `scripts/verify-bootimg.py`: `boot-tulip-test.img` PASS (msm 0x159, board 0x40008), `boot-tulip-shenchao-test.img` PASS (0x40008), `boot-whyred-test.img` PASS (0x30008 0x10008).
- `sha256sum -c SHA256SUMS`: all 11 assets OK.
- DTBs in this release are byte-identical to `dtbs/` in the repo.
- Built defconfig confirms `CONFIG_SND_SOC_QDSP6_Q6VOICE=m`, `CONFIG_QCOM_IPA_RMNET_IOCTL=y`, `CONFIG_ARM_QCOM_CPUFREQ_HW=y`, `CONFIG_QCOM_CPR3=y`, `CONFIG_QCOM_SPMI_RRADC=y`.

## Still open

Handset validation only: charger/fuel gauge, cpufreq/CPR3, tas2557 playback, Q6Voice call audio, Keymaster/Gatekeeper, entropy (`ENODEV`), QSEECom cold image (`-EOPNOTSUPP`, heap 27 / feature 15 vendor definitions missing).
