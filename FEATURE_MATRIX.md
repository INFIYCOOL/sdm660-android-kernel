# Feature matrix (tulip) - status: works / partial / broken / missing / untested
| Feature | Mainline status | Notes |
|---|---|---|
| Boot + USB gadget | partial | The 5fc236c handset capture shows the Android USB state as CONFIGURED, a working serial stream and second-stage init. Android ADB and framework startup remain unverified. |
| Android storage and keys | partial | Five logical volumes and metadata mounted on hardware. The 9b4c823 candidate addresses generic partition labels. QSEECom, Keymaster and encrypted userdata unlock remain open. The diagnostic keeps eMMC read-only. |
| Display (Shenchao E7T) | partial | DSI bound and `msmdrmfb` registered; visible output is not confirmed. Patch 0009 enables the PM660L backlight driver's string detection after overvoltage faults, as in the [Tulip vendor PMIC configuration](https://github.com/INFIYCOOL/android_kernel_xiaomi_sdm660_419/blob/889ecda6e9bd0ba709ef31521b9715602dbaa9c2/arch/arm64/boot/dts/vendor/qcom/xiaomi/longcheer/common/longcheer-pm660.dtsi). Fault recovery is not hardware-tested. |
| Touchscreen | untested | Novatek early module and dependencies are packaged. The mainline client address matches the vendor firmware-report address. Handset input events are unverified. [4.19 cross-check](docs/REFERENCE_4_19.md) |
| Buttons (power/vol) | untested | |
| GPU (Adreno 509, freedreno) | partial | On Tulip, the firmware-equipped diagnostic loaded both `a530_pm4.fw` and `a530_pfp.fw`. No completed GPU workload was logged; acceleration is unverified. See [firmware test](docs/FIRMWARE.md#tulip-serial-gpu-diagnostic-linux-736). |
| eMMC / SD | partial | The 7.3.6 kernel enumerated the 58.2 GiB internal eMMC as `mmcblk0`; removable SD was not tested. |
| Charging / fuel gauge | untested | Early module list includes SMBx, PMI8998 fuel gauge, ADC and temperature alarm drivers. Module insertion cannot establish safe charging behavior on hardware. |
| Wi-Fi | untested | WCN3990 calibration conversion passed a 25-entry offline comparison. Board selection and association need hardware evidence. [Firmware](docs/FIRMWARE.md) |
| Bluetooth | untested | |
| Audio (speaker/headphones/mic) | untested | |
| Modem voice/SMS | untested | |
| Modem data (IPA) | untested | Patches 0013 and 0014 add IPA v2.6L and enable BAM. The Tulip vendor list includes IPA and RMNET. QMI registration and mobile data are unverified. [Driver provenance](docs/UPSTREAM_7.3.md) |
| GPS | untested | |
| Sensors | untested | |
| Notification LED | untested | Multicolor LED, PBS and LPG modules staged before vendor. |
| Vibrator/haptics | untested | PMI8998 haptics driver staged before vendor. |
| Infrared | untested | RC core and GPIO IR transmitter staged before vendor. |
| Fingerprint | untested | |
| Camera | untested | |
