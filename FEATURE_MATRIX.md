# Feature matrix (tulip) - status: works / partial / broken / missing / untested
| Feature | Mainline status | Notes |
|---|---|---|
| Boot + USB gadget | partial | The 28632a1 handset log reached Android second-stage init with USB configured. QEMU mounted ADB, MTP and PTP FunctionFS endpoints. Real transfers and framework startup remain unverified. |
| Android storage and keys | partial | The handset mounted five logical volumes and metadata. [Keymaster and Gatekeeper abort](docs/TULIP_SECURITY.md). QEMU passed encrypted Unicode lookup, key eviction, restoration and read-only F2FS probes with a saved error flag. The [firmware diagnostic](handoff/tulip-7.3.8/b863606/README.md) checks five trusted app filenames. Userdata, cache and persist still need device evidence. |
| QSEECom for vendor HALs | blocked | [ARM64 kernel tests](handoff/tulip-7.3.8/8972c2e/README.md) cover imported buffer ownership and listener lifecycle. The handset still needs DMA mapping, secure transport, the legacy device and trusted app execution. |
| Hardware entropy | blocked | The phone loaded both RNG drivers. The Qualcomm driver reported no TRNG support and Android's hardware read returned ENODEV. |
| Display (Shenchao E7T) | partial | DSI bound and `msmdrmfb` registered; visible output is not confirmed. Patch 0009 enables the PM660L backlight driver's string detection after overvoltage faults, as in the [Tulip vendor PMIC configuration](https://github.com/INFIYCOOL/android_kernel_xiaomi_sdm660_419/blob/889ecda6e9bd0ba709ef31521b9715602dbaa9c2/arch/arm64/boot/dts/vendor/qcom/xiaomi/longcheer/common/longcheer-pm660.dtsi). Fault recovery is not hardware-tested. |
| Touchscreen | partial | NT36672A registered as input4 on the 5fc236c handset boot. Touch events remain unverified. [4.19 cross-check](docs/REFERENCE_4_19.md) |
| Buttons (power/vol) | untested | |
| GPU (Adreno 509, freedreno) | partial | On Tulip, the firmware-equipped diagnostic loaded both `a530_pm4.fw` and `a530_pfp.fw`. No completed GPU workload was logged; acceleration is unverified. See [firmware test](docs/FIRMWARE.md#tulip-serial-gpu-diagnostic-linux-736). |
| eMMC / SD | partial | The 7.3.6 kernel enumerated the 58.2 GiB internal eMMC as `mmcblk0`; removable SD was not tested. |
| Charging / fuel gauge | untested | The health HAL prefers the battery status over the charger status. Host fixtures passed. Charging, thermal protection and readings need hardware validation. |
| Wi-Fi | untested | The guest registered cfg80211 without regulatory database errors. Tulip includes signed wireless-regdb 2026.09.03. WCN3990 conversion passed a 25-entry comparison. Board selection, MAC persistence and association need hardware evidence. [Firmware](docs/FIRMWARE.md) |
| Bluetooth | untested | QEMU registered Bluetooth. Staging pairs WCN3990 patch and NVM by ROM version. Patches 0039/0041 add the WCN3990 SLIMbus controller and Bluetooth SCO audio codec (`wcn3990-slim`), and 0040 carries the WCN3990 FM radio packets over HCI Drv from hci_qca. A phone connection, SCO call audio and FM remain untested. |
| Audio (speaker/headphones/mic) | untested | QEMU registered ALSA. Staging includes TAS2557 DSP firmware if available. Patch 0032 fixes TAS2557 ASI1 word length; 0039 adds WCN3990 SLIMbus SCO. No physical playback or recording test. |
| Modem voice/SMS | untested | Patch 0033 adds Q6Voice (MVM, CVS, CVP) for call audio routing; Q6Voice modules are in the initramfs load list and the kernel build is CI-verified. Physical MSS startup, actual calls and SMS need hardware. |
| Modem data (IPA) | partial | Patches 0013–0014 add IPA v2.6L; patch 0034 fixes downlink checksum trailer parsing; patch 0035 adds MAPv3 uplink offload (RMNET_FLAGS_EGRESS_MAP_CKSUMV3). `f6d0c18a` endpoint-checksum-on was skipped: our v2.6L AP↔modem endpoints stay at checksum=false per in-tree firmware warning. Mobile data QMI registration is unverified. |
| GPS | untested | |
| Sensors | partial | [QEMU](handoff/tulip-7.3.8/be09c0d/qemu-results.txt) registered the sensor manager, five IIO drivers, registry and PD mapper. Staging handles the board registry. Physical discovery, Android sensor HAL integration and samples remain open. |
| Backlight and notification LED | untested | Host fixtures exercised brightness scaling, white LED flashing and cancellation. Patch 0037 makes the pattern trigger start with an endless repeat count. Both sysfs paths require handset confirmation. |
| Vibrator/haptics | partial | The handset registered spmi_haptics as input5. Patch 0017 selects ERM with a square waveform; patch 0036 scales the strong/weak magnitudes to the full range. Physical vibration remains untested. |
| Infrared | untested | Android AIDL service added for LIRC. Host tests exercised the transmitter with simulated I/O. Android build, policy and physical IR output remain unverified. |
| Fingerprint | untested | |
| Camera | untested | |
