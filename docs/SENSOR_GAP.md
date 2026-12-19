# Sensor gap analysis — Tulip Android 17

## Hardware state
- **DTB**: `out/tulip-738/sdm636-xiaomi-tulip.decode` (3382 lines)
- **Active I2C buses**: `c175000` (touchscreen only), `c1b5000` (audio codec TAS2557)
- **Disabled I2C buses**: `c176000`, `c177000`, `c178000`, `c1b5000`, `c1b6000`, `c1b7000`, `c1b8000`
- **IIO/sensor nodes**: zero matches for accel, gyro, proximity, light, als, smgr in DTB
- **Android SMGR modules**: `modules.all` lists `sns_smgr`, `qcom_smgr`, `qcom_smgr_accel/gyro/mag/prox/pressure` from `init.modules.rc`
- **No sensor HAL** exists in the Android product tree

## Root cause
No hardware sensor children exist under any I2C controller node in the DTB. Enabling the disabled I2C buses and instantiating real sensor children with IIO drivers is required before SMGR can bind.

## Prerequisites to close this gap

| # | Concrete dependency | Evidence needed from |
|---|-------------------|------------------------|
| 1 | Identify which DTB I2C bus carries physical sensors (accel/gyro/mag/als/prox) | Out-of-band hardware probing or Infinity-X 4.3 runtime dump of `/sys/bus/i2c/devices/` |
| 2 | Add sensor child nodes under the correct I2C bus in the device overlay | Target DTB patch matching the enabled bus; compatible string from actual sensor datasheet or kernel `i2c:client-list` |
| 3 | Enable `CONFIG_IIO_*` kernel drivers for the matched sensors | Kernel `.config` entry for each sensor (e.g. `CONFIG_IIO_ACCEL`, `CONFIG_IIO_MAGN`) |
| 4 | Wire SMGR to the IIO bus via `android/device/generic/sdm660/tulip/sensors.rc` or an eventually-sourced `sensors.d` file | Actual boot log showing `qcom_smgr` probe and sensor list from `/sys/bus/iio/devices/` |
| 5 | HAL initialization, axis remapping, calibration data and wakeup/FMQ integration | Final `android.hardware.sensors-impl` build and CTS Sensor test |
| 6 | Product selects a physical sensors HAL (not mock) | `lineage_tulip.mk` or device make entry |

## Sample I2C overlay fragment (pattern only — real addresses required)

```
&i2c_c176000 {
    status = "okay";
    accelerometer@18 {
        compatible = "<real-driver>";
        reg = <0x18>;
        mount-matrix = "1, 0, 0, 0, 1, 0, 0, 0, 1";
    };
};
```

## Verification gate
`adb shell "cat /sys/bus/iio/devices/*/name"` returns real sensor names, not empty.
No progress on sensor axis/correctness validation without Steps 1–2.
