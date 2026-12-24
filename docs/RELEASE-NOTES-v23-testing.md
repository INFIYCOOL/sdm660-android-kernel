# v23-testing release notes (beta)

Kernel: **7.3.9-sdm660+** · branch `mainline-android-port` · head `5ce7520` (release built from `3d7aeb2` + docs)

No image here is a verified daily driver. Nothing in this repository has booted on a physical handset in this cycle; handset validation of haptics, LED pattern trigger, Q6Voice call audio, WCN3990 Bluetooth SCO and FM radio is still required.

## Changes since v22-testing

| Patch | Subject | Upstream source |
|---|---|---|
| 0036 | haptics: full-range rumble strength | `92236b9f` |
| 0037 | leds: pattern trigger starts endless repeat | `b1ce8a06` |
| 0038 | asoc: qcom: qdsp6: q6voice follow-ups (14 commits) | `6105ce48`, `81072cb5`, `d1141670`, `a13920d8`, `9aa27891`, `6b7ede24`, `fe3e8a8a`, `bd02b282`, `3cad1f5e`, `be20b539`, `384561da`, `241f94bd`, `6779aa8d`, `a2b87f10` |
| 0039 | asoc/slimbus: WCN3990 Bluetooth SCO audio over SLIMbus | `86c7a28c`, `e7cc1073`, `d9aef48a`, `89c82ed8`, `d0e8da07`, `dfbca075`, `2948f706`, `3d45a8ac`, `816134aa`, `1fdae05c`, `3b815bcb`, `46d7d406`, `c2c40ed3`, `77e73c16` |
| 0040 | Bluetooth: hci_qca carries the WCN3990 FM radio packets over HCI Drv | `210e7fd8`, `3ca95e7c` |
| 0041 | arm64: dts: tulip: enable the WCN3990 SLIMbus and Bluetooth SCO links | `df819b8e` re-derived for tulip |

- **Q6Voice** follow-ups: session naming by VSID, LPI MI2S ports, per-path runtime, moving a running call to new ports, TX mute control, call recording (`VOICE_RECORD_RX`/`VOICE_RECORD_TX`), voice record DAIs and routes, codec-less back ends; `q6mvm`/`q6cvs`/`q6cvp`/`q6voicedai` DT nodes now live in `sdm630.dtsi` and the tulip sound card gains the `CS-Voice`, `Voice Downlink Capture` and `Voice Uplink Capture` DAI links.
- **WCN3990 Bluetooth SCO**: SDK660 SLIMbus NGD controller + BAM, `SLIMBUS_7`/`SLIMBUS_8` LPI ports, the `wcn3990-slim` codec driver (`CONFIG_SND_SOC_WCN3990_SLIM=m`), sm8250 card SLIMbus support, and the tulip `Bluetooth SCO Playback`/`Bluetooth SCO Capture` DAI links.
- **WCN3990 FM radio**: FM commands/events carried over the HCI Drv user channel from `hci_qca`.
- **Haptics**: strong magnitude is passed raw, weak `>>2`, `vmax` scaled by `U16_MAX`.
- **LED trigger pattern**: starts with an endless repeat count (`-1`).
- **Module payload**: `snd-soc-wcn3990-slim`, `slimbus`, `slim-qcom-ngd-ctrl` added to `tulip/modules.all` (99 total) and `tulip/init.modules.rc`.

## CI evidence

- `0036`-`0039` (commit `80d67df`): 51528544256 (GCC), 51528562577 (Neutron) green
- `0040` (`797fa06`): 51531180492 (GCC), 51531185433 (Neutron) green
- `0041` (`3d7aeb2`): 51534725539 (GCC), 51534731417 (Neutron) green

## Verification

- `scripts/check-tulip-modules.py modules.tar`: 7.3.9-sdm660+, all 99 Tulip vendor modules, hard dependencies and init load list match.
- `scripts/verify-bootimg.py`: `boot-tulip-test.img` PASS (msm 0x159, board 0x40008), `boot-tulip-shenchao-test.img` PASS (0x40008), `boot-whyred-test.img` PASS.
- `sha256sum -c SHA256SUMS`: all 11 assets OK.
- DTBs in this release are byte-identical to `dtbs/` in the repo (tulip, tulip-shenchao, whyred-shenchao, whyred-tianma).
- Built defconfig confirms `CONFIG_SND_SOC_WCN3990_SLIM=m`, `CONFIG_SND_SOC_QDSP6_Q6VOICE=m`, `CONFIG_SND_SOC_QDSP6_Q6VOICE_DAI=m`, `CONFIG_QCOM_IPA_RMNET_IOCTL=y`, `CONFIG_ARM_QCOM_CPUFREQ_HW=y`, `CONFIG_QCOM_CPR3=y`, `CONFIG_QCOM_SPMI_RRADC=y`.
- modules.tar contains `snd-soc-wcn3990-slim.ko.zst`, `slimbus.ko.zst`, `slim-qcom-ngd-ctrl.ko.zst` and the six `q6*.ko.zst`.

## Still open

Handset validation only: charger/fuel gauge, cpufreq/CPR3, tas2557 playback, Q6Voice call audio, WCN3990 Bluetooth SCO and FM radio, haptics, LED pattern trigger, Keymaster/Gatekeeper, entropy (`ENODEV`), QSEECom cold image (`-EOPNOTSUPP`, heap 27 / feature 15 vendor definitions missing).
