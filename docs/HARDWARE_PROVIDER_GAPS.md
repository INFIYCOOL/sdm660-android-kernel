# Hardware provider gaps status

Each area is verified against the saved Tulip DTB decode
(`out/tulip-738/sdm636-xiaomi-tulip.decode`) and the Android product tree.
None of these has been validated on a running Android image.

| Area | Kernel/DTB state | Android provider state | Next concrete step |
| --- | --- | --- | --- |
| Wi-Fi | `wifi@18800000` (`qcom,wcn3990-wifi`) is `okay` with 12 IRQs and a memory-region. `CONFIG_ATH10K=m` and `CONFIG_ATH10K_SNOC=m` are set; verified `ath10k_snoc_dt_match[]` carries `qcom,wcn3990-wifi` (`out/tulip-738/snoc.c:1724`) and honors the DTB's `qcom,snoc-host-cap-8bit-quirk` (`snoc.c:1364`). | `hostapd`, `wpa_supplicant`, `wificond` and the `wifi.interface=wlan0` property are wired in `device.mk`; the vendor `IWifi` backend is still unverified. | Firmware (`board-2.bin`, `firmware-5.bin`) is packed by `scripts/tulip-ath10k.py`; the Tulip DTS enables `&wifi` with all supplies (`sdm636-xiaomi-tulip.dts:891`), and `wlan_msa_mem` backs the node. Remaining blocker: handset boot to observe the SNOC probe and association. |
| Bluetooth | `wcn3990` provides BT over SMD/UART; `CONFIG_BT_QCOMSMD=m`. No `brcm` firmware path applies. | Linux HCI service selected; no registered controller yet. | Stage `qca/` BT firmware and confirm the SMD channel probes; then verify HCI registration. |
| Charging | `qcom,pm660-charger` and `qcom,pmi8998-fg` are `okay` in the DTB. | AIDL health v5 reads power supplies. | Verify the fuel-gauge/charger drivers bind and report real values on hardware. |
| Audio | `sndcard` and `ti,tas2557` codec are present on I2C `c1b6000`. | Audio 7.0 HAL built against pinned headers. | Load the ALSA card and verify playback/capture on hardware. |
| Suspend/resume | No dedicated DTB node. | n/a | Measure with `rtcwake`/`suspend` on a booting image; blocked until boot is demonstrated. |
| Display | DSI panel nodes present (Shenchao/Tianma). | Composer3 v5 / MSM HIDL allocator selected. | Enforcing SP-HAL loading and DRM/EGL presentation on hardware. |
| Cellular | Modem transport nodes exist (QRTR/IPA/rmnet). | Telephony packages present; no working Radio provider. | Implement a Radio/RIL provider; modem transport alone does not answer Android radio requests. |
| GNSS | Modem transport shared with cellular. | Upstream mock service only. | Establish the GNSS data transport and a physical provider. |
| Hardware codecs | Venus is `okay`; `firmware-name = qcom/venus-4.4/venus.mdt`. | No selected OMX/C2 Venus adapter. | Provide a C2/OMX Venus adapter and validate decode on hardware. |
| Sensors | No IIO/sensor nodes in DTB; see `docs/SENSOR_GAP.md`. | No sensor HAL. | Requires sensor identification (I2C bus/address) first. |
| Camera | CAMSS and CCI disabled; no sensor children; see `docs/CAMERA_GAP.md`. | No camera HAL. | Requires physical sensor identification first. |

## Verification rule
A kernel node marked `okay` only proves the DT describes hardware. It does not prove the driver binds, the firmware loads, or Android receives data. Each row needs a running-image observation before it can be marked complete.

## Bluetooth supply cross-check (2026-12-20)

The `qcom,wcn3990-bt` node sits on `&blsp2_uart1` in the Tulip DTS
(`out/tulip-738/dt/arch/arm64/boot/dts/qcom/sdm636-xiaomi-tulip.dts:219-224`).
The downstream vendor node is `qca,wcn3990` in `sdm660.dtsi:480-492`, and
its supplies map to the mainline node as follows:

| Downstream | Mainline |
| --- | --- |
| `qca,bt-vdd-core-supply = <&pm660_l9>` | `vddxo-supply = <&vreg_l9a_1p8>` |
| `qca,bt-vdd-pa-supply = <&pm660_l6>` | `vddrf-supply = <&vreg_l6a_1p3>` |
| `qca,bt-vdd-ldo-supply = <&pm660_l19>` | `vddch0-supply = <&vreg_l19a_3p3>` |
| `qca,bt-chip-pwd-supply = <&pm660l_bob_pin1>` | `vddio-supply = <&vreg_l13a_1p8>` |

Three of the four names agree. The fourth does not: downstream powers the
chip with BOB pin 1 (3.6 V), while the mainline node uses L13A (1.78-1.95 V),
which `tulip-base.dtsi:78-83` also marks `regulator-always-on` and which the
Tulip DTS comments describe as the LPDDR4 rail. The mainline dts line even
carries `// chip-pwd-supply ? // TODO: check`. That is a likely regulator
mismatch for the chip-power input, and it cannot be resolved without the
handset or a clearer schematic. Do not change the supply without evidence:
unbinding L13A could remove an always-on rail that other hardware needs.

`CONFIG_BT_QCOMSMD=m` and `CONFIG_BT=m` are enabled, and the WCN3990
`crbtfw<rom>.tlv`/`crnv<rom>.bin` pair is matched and staged. The remaining
kernel-side gap is the runtime probe and ROM-version match, which needs a
booting image on the handset.

## Bluetooth clock and driver match (2026-12-20)

- The pinned `hci_qca` (`out/tulip-738/hci_qca.c:2788`) matches
  `qcom,wcn3990-bt`, so the DT node binds to the WCN3990 data.
- The UART pinmux in `sdm630.dtsi:690-718` maps GPIO16-19 to `blsp_uart5`
  with pull-up on RX and pull-down on CTS, matching the module. The Tulip
  DTS only flips `&blsp2_uart1` to `okay` and adds the child node.
- The driver enables an optional `susclk` with the regulators
  (`hci_qca.c:2322-2366`) and reads `max-speed` (`:2415`). The Bluetooth
  node has `max-speed = <3200000>` but no `clocks` property, while the
  vendor `bt_wcn3990` node drives `RPM_SMD_RF_CLK1_PIN` (`sdm660.dtsi:486-487`).
  The WCN3990 reference clock may therefore be unmanaged on mainline.
  The WiFi node already consumes the same RPM clock
  (`sdm630.dtsi:2656`), so the clock provider exists in the mainline DT.
- Adding `clocks = <&rpmcc RPM_SMD_RF_CLK1_PIN>; clock-names = "susclk";`
  to the Bluetooth node is the plausible fix, but it changes a hardware
  DT without a handset observation. Verify which clock the vendor BT driver
  enables before applying it.

### BT configuration cross-check

The defconfig already provides the BT stack pieces this node needs:
`CONFIG_BT_HCIUART_QCA=y`, `CONFIG_BT_QCOMSMD=m`, `CONFIG_BT_QCA=m`,
`CONFIG_SERIAL_MSM=y` for the `qcom,msm-uartdm` UART, and
`CONFIG_SERIAL_DEV_BUS=y` for the serdev child. The CI module tree also carries
`btqca.ko` and `hci_uart.ko`, so the WCN3990 firmware download path is built.
Remaining BT work is therefore runtime-observable only: regulator/clock
bring-up, ROM-version match and HCI registration on the handset.
