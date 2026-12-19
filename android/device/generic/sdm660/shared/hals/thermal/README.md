# sdm660 thermal HAL (experimental, default off)

AIDL `android.hardware.thermal` V2 service that enumerates
`/sys/class/thermal/thermal_zone*`, maps zone names (from the sdm636/qcom
DTS) to Android `TemperatureType`s, and reports temperature plus a
severity computed from conservative passive thresholds
(60/80/95/115/125 C).

Enabled only with `TULIP_EXPERIMENTAL_THERMAL=true` in the Tulip product.
It is not selected by default because:

- Severity thresholds are uncalibrated against real Tulip skin/battery
  policy.
- No cooling device is implemented (`getCoolingDevices` returns empty);
  kernel governors own throttling.
- No target or VTS run has validated it.

The kernel side is already present in the mainline DT: `pm660_rradc`,
`pm660_charger`, `pm660_fg` and the `pm660-thermal` zone, with
`QCOM_SPMI_RRADC/ADC5`, `CHARGER_QCOM_SMB2` and `QCOM_TSENS` enabled in
`sdm660_android_defconfig`.
