# Feature matrix (tulip) - status: works / partial / broken / missing / untested
| Feature | Mainline status | Notes |
|---|---|---|
| Boot + USB gadget | partial | The 28632a1 handset log reached Android second-stage init with USB configured. The Tulip product sets the FunctionFS controller. Android ADB and framework startup remain unverified. |
| Android storage and keys | partial | The handset verified the SDHCI path, mounted five logical volumes and metadata, and passed the listener wait. Keymaster and Gatekeeper abort. The new Unicode kernel passed encrypted F2FS remounts in QEMU. Physical userdata remains unverified. |
| Display (Shenchao E7T) | partial | DSI bound and `msmdrmfb` registered; visible output is not confirmed. Patch 0009 enables the PM660L backlight driver's string detection after overvoltage faults, as in the [Tulip vendor PMIC configuration](https://github.com/INFIYCOOL/android_kernel_xiaomi_sdm660_419/blob/889ecda6e9bd0ba709ef31521b9715602dbaa9c2/arch/arm64/boot/dts/vendor/qcom/xiaomi/longcheer/common/longcheer-pm660.dtsi). Fault recovery is not hardware-tested. |
| Touchscreen | partial | NT36672A registered as input4 on the 5fc236c handset boot. Touch events remain unverified. [4.19 cross-check](docs/REFERENCE_4_19.md) |
| Buttons (power/vol) | untested | |
| GPU (Adreno 509, freedreno) | partial | On Tulip, the firmware-equipped diagnostic loaded both `a530_pm4.fw` and `a530_pfp.fw`. No completed GPU workload was logged; acceleration is unverified. See [firmware test](docs/FIRMWARE.md#tulip-serial-gpu-diagnostic-linux-736). |
| eMMC / SD | partial | The 7.3.6 kernel enumerated the 58.2 GiB internal eMMC as `mmcblk0`; removable SD was not tested. |
| Charging / fuel gauge | untested | Early module list includes SMBx, PMI8998 fuel gauge, ADC and temperature alarm drivers. Module insertion cannot establish safe charging behavior on hardware. |
| Wi-Fi | untested | WCN3990 calibration conversion passed a 25-entry offline comparison. Board selection and association need hardware evidence. [Firmware](docs/FIRMWARE.md) |
| Bluetooth | untested | QEMU registered Bluetooth. Staging pairs WCN3990 patch and NVM by ROM version. A phone connection remains untested. |
| Audio (speaker/headphones/mic) | untested | QEMU registered ALSA. Staging includes TAS2557 DSP firmware if available. No physical playback or recording test. |
| Modem voice/SMS | untested | |
| Modem data (IPA) | untested | Patches 0013 and 0014 add IPA v2.6L and enable BAM. The Tulip vendor list includes IPA and RMNET. QMI registration and mobile data are unverified. [Driver provenance](docs/UPSTREAM_7.3.md) |
| GPS | untested | |
| Sensors | untested | |
| Notification LED | untested | Multicolor LED, PBS and LPG modules staged before vendor. |
| Vibrator/haptics | partial | The handset registered spmi_haptics as input5. Patch 0017 selects ERM with a square waveform. Physical vibration remains untested. |
| Infrared | untested | RC core and GPIO IR transmitter staged before vendor. |
| Fingerprint | untested | |
| Camera | untested | |
