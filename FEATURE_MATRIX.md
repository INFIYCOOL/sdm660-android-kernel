# Feature matrix (tulip) - status: works / partial / broken / missing / untested
| Feature | Mainline status | Notes |
|---|---|---|
| Boot + USB gadget | partial | The 28632a1 handset log reached Android second-stage init with USB configured. QEMU mounted ADB, MTP and PTP FunctionFS endpoints. Real transfers and framework startup remain unverified. |
| Android storage and keys | partial | The handset mounted five logical volumes and metadata. [Keymaster and Gatekeeper abort](docs/TULIP_SECURITY.md). The [SDK guest](CURRENT_STATUS.md) reached writable ext4 and set a v2 policy on `/data/vendor` under enforcing SELinux. ARM64 tests passed a raw 64 KiB ciphertext comparison and F2FS key eviction and restoration. Encrypted unlock, cache and persist still need handset evidence. |
| QSEECom for vendor HALs | blocked | [Gated Neutron build](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49451971183) linked the experimental driver. [ARM64 tests](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49454754256) cover concurrent client release, buffer ownership and listener lifecycle. The standard build keeps the driver off. Secure transport and trusted app execution still need implementation and handset evidence. |
| Hardware entropy | blocked | The phone loaded both RNG drivers. The Qualcomm driver reported no TRNG support and Android's hardware read returned ENODEV. |
| Display (Shenchao E7T) | partial | DSI bound and `msmdrmfb` registered; visible output is not confirmed. Patch 0009 enables the PM660L backlight driver's string detection after overvoltage faults, as in the [Tulip vendor PMIC configuration](https://github.com/INFIYCOOL/android_kernel_xiaomi_sdm660_419/blob/889ecda6e9bd0ba709ef31521b9715602dbaa9c2/arch/arm64/boot/dts/vendor/qcom/xiaomi/longcheer/common/longcheer-pm660.dtsi). Fault recovery is not hardware-tested. |
| Touchscreen | partial | NT36672A registered as input4 on the 5fc236c handset boot. Touch events remain unverified. [4.19 cross-check](docs/REFERENCE_4_19.md) |
| Buttons (power/vol) | untested | The v16 kernel includes the PM8941 and GPIO input drivers. Both panel DTBs use codes 114, 115 and 116 for volume down, volume up and power. [Android 16 Generic.kl](https://android.googlesource.com/platform/frameworks/base/+/android-16.0.0_r1/data/keyboards/Generic.kl) maps all three. Physical key events and wake behavior need handset verification. |
| GPU (Adreno 509, freedreno) | partial | On Tulip, the firmware-equipped diagnostic loaded both `a530_pm4.fw` and `a530_pfp.fw`. No completed GPU workload was logged; acceleration is unverified. See [firmware test](docs/FIRMWARE.md#tulip-serial-gpu-diagnostic-linux-736). |
| eMMC / SD | partial | The 7.3.6 kernel enumerated the 58.2 GiB internal eMMC as `mmcblk0`; removable SD was not tested. |
| Charging / fuel gauge | untested | The health HAL prefers the battery status over the charger status. Host fixtures passed. Charging, thermal protection and readings need hardware validation. |
| Wi-Fi | untested | The guest registered cfg80211 without regulatory database errors. Tulip includes signed wireless-regdb 2026.09.03. WCN3990 conversion passed a 25-entry comparison. Board selection, MAC persistence and association need hardware evidence. [Firmware](docs/FIRMWARE.md) |
| Bluetooth | untested | QEMU registered Bluetooth. Staging pairs WCN3990 patch and NVM by ROM version. A phone connection remains untested. |
| Audio (speaker/headphones/mic) | untested | QEMU registered ALSA. Staging includes TAS2557 DSP firmware if available. No physical playback or recording test. |
| Modem voice/SMS | untested | Host fixtures verified MSS selection, shared-memory ranges and RAM-only modem storage writes. QEMU exercised bidirectional QRTR file transfers and a synthetic modem-storage QMI sector round trip. Actual MSS startup, calls and SMS remain open. |
| Modem data (IPA) | untested | Patches 0013 and 0014 add IPA v2.6L and enable BAM. The Tulip vendor list includes IPA and RMNET. QMI registration and mobile data are unverified. [Driver provenance](docs/UPSTREAM_7.3.md) |
| GPS | untested | |
| Sensors | partial | [QEMU](handoff/tulip-7.3.8/be09c0d/qemu-results.txt) registered the sensor manager, five IIO drivers, registry and PD mapper. Staging handles the board registry. Physical discovery, Android sensor HAL integration and samples remain open. |
| Backlight and notification LED | untested | Host fixtures exercised brightness scaling, white LED flashing and cancellation. Both sysfs paths require handset confirmation. |
| Vibrator/haptics | partial | The handset registered spmi_haptics as input5. Patch 0017 selects ERM with a square waveform. Physical vibration remains untested. |
| Infrared | untested | Android AIDL service added for LIRC. Host tests exercised the transmitter with simulated I/O. Android build, policy and physical IR output remain unverified. |
| Fingerprint | untested | |
| Camera | untested | |
