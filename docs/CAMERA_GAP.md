# Camera gap analysis — Tulip Android 17

## Hardware state (from `out/tulip-738/sdm636-xiaomi-tulip.decode`)
- **CAMSS**: `camss@ca00020`, compatible `qcom,sdm660-camss`, `status = "disabled"`
- **CCIp**: `cci@ca0c000`, compatible `qcom,msm8996-cci`, `status = "disabled"`, with two empty `i2c-bus@0/@1` children
- **No camera sensor child nodes** under either CCI bus in the DTB
- **No camera HAL** exists in the Android product tree
- Venus video codec (`video-codec@cc00000`) is `okay` but is not a camera pipeline

## Root cause
Both the camera processing pipeline (CAMSS) and its control bus (CCI) are disabled, and the CCI buses have no sensor children. Enabling them without a real sensor driver and graph would produce a pipeline that can never capture.

## Prerequisites to close this gap

| # | Concrete dependency | Evidence needed from |
|---|-------------------|------------------------|
| 1 | Identify the physical camera sensors (model, I2C address, CCI bus, lanes, reset/power GPIOs) | Infinity-X 4.3 runtime dump of `/sys/bus/i2c/devices/`, camera HAL logs, or a schematic/teardown |
| 2 | Enable `camss@ca00020` and `cci@ca0c000` and add sensor child nodes with real compatible strings | Target DTB patch; compare against the stock Xiaomi 4.19 DTB in `out/` |
| 3 | Provide sensor driver and CSIPHY/CSID/VFE graph links (endpoints, data lanes) | Kernel driver sources plus DTB graph evidence |
| 4 | Enable the relevant CAMSS/CCI/CSIPHY kernel configs | Kernel `.config` entries |
| 5 | Provide an Android camera HAL (`android.hardware.camera.provider`) and camera2 metadata | Real HAL source; a mock provider is not a substitute |
| 6 | Validate capture through the HAL and CTS Camera tests | Physical device |

## Verification gate
A real camera frame is produced by the Android camera HAL on hardware. Enabling CAMSS alone is not progress toward a working camera.

## Existing blocker note
Every prerequisite above needs physical-device information or vendor source that is not in this repository yet. Until Step 1 evidence exists, any CAMSS enablement would be unverifiable guesswork.
