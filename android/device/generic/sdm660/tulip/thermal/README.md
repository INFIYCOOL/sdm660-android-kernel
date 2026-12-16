# Tulip physical thermal bring-up

This is a limited physical telemetry and critical-trip provider using frozen
`android.hardware.thermal` AIDL V3 from Lineage hardware/interfaces commit
`a0221f11248a924532444fc7de85d41998b9fe1e`. It does not establish a complete Android
thermal mitigation policy. Default product selection remains disabled following
the independent service review. In an existing Android build tree, explicitly
set `TULIP_EXPERIMENTAL_THERMAL=true` when building to select the service.

## Physical backend

The two supplied panel DTBs have identical thermal definitions. The TSENS zones
are `aoss-thermal`, `cpuss0-thermal`, `cpuss1-thermal`, `cpu0-thermal` through
`cpu3-thermal`, `pwr-cluster-thermal` and `gpu-thermal`. The PMIC alarm zones are
`pm660-thermal` and `pm660l-thermal`. Discovery uses their exact `type` names;
numeric sysfs indices do not define sensor identity. All eleven must appear
before registration. Startup retries for at most 30 attempts to allow the
`qcom-spmi-temp-alarm` module to probe; init can restart a failed attempt.

| Zones | DT trips, Celsius | Reported shutdown threshold |
| --- | --- | --- |
| aoss | hot 105 | unavailable |
| cpuss0/1 | hot 125 | unavailable |
| cpu0..3, pwr-cluster | passive 70, critical 110 | 110 |
| gpu | passive 85, hot 90, critical 110 | 110 |
| pm660, pm660l | passive 95, critical 125 | 125 |

The backend snapshots real sysfs trips and rejects later metadata changes. It
reads signed integer millidegrees and reports Celsius; malformed, missing,
overflowing, out-of-range or identity-changed attributes fail explicitly. A failed
sample publishes no partial vector or hysteresis changes. Unsupported threshold
slots, including all cold-throttling thresholds, are NaN. Shutdown hysteresis is
1 Celsius for TSENS critical trips and 2 Celsius for the PMIC critical trips.

Only the GPU has a DT cooling map. The required runtime cooler is
`devfreq-5000000.gpu`; its `gpu-thermal/cdevN` link and passive-trip-0 association
must resolve to that cooler. Optional observed CPU coolers use `cpufreq-cpuN`.
Cooling state is the kernel's `cur_state`, bounded by the discovered `max_state`.
The service never writes governor, emulation, cooling-state or trip controls.
SELinux labels both `/class/thermal` and `/devices/virtual/thermal` and grants
the default thermal HAL domain read access only. Actual enforcing policy and DAC
behavior still require a target build and runtime checks.

## Deliberate limitations

Critical trips support Android SHUTDOWN under the kernel's normal hardware
protection behavior. Hot and unbound passive trips do not justify Android LIGHT
through EMERGENCY or a fabricated graded policy. Temperature getters therefore
return `EX_ILLEGAL_STATE` when an active cooler cannot be graded truthfully.
An active CPU cooler always triggers this error because the audited DT has no
CPU cooler-to-zone association. The single bound GPU's critical SHUTDOWN can be
reported despite GPU cooling. Raw cooling getters remain independent of failed
temperature reads. Callback delivery preserves independently valid critical
events even while unrelated cooling cannot be graded; it suppresses false NONE
events for affected components and replays their state after recovery.

PM660L lacks an ADC channel. Its kernel driver reports alarm-stage estimates,
including a retained default 37 Celsius, rather than a fresh die measurement.
PM660 can also fall back to estimation on some ADC errors. These are unmodified
kernel readings, not skin or battery temperature. There is no calibrated skin
sensor/model, graded mitigation policy or supported skin forecast. Negative
forecast intervals return illegal argument; other forecasts return unsupported
operation. AIDL V3 cooling `powerLimitMw`, `powerMw` and `timeWindowMs` remain at
parcelable defaults: these fields are unavailable, not measured zero power.

The worker polls every 250 ms, matching the DT passive polling interval. The
kernel performs protection independently and may shut down before a userspace
callback. Built-in ordering stays fixed after initialization; errors never remove
a failed device from the list. Binder callbacks execute outside the sampling
lock, and subscription identities prevent an old failed callback transaction
from deleting a newer registration. No new service-context override is needed
for standard `android.hardware.thermal.IThermal/default`.

## Verification

```sh
TMPDIR=/dev/shm bash tests/test-tulip-thermal.sh
TMPDIR=/dev/shm python3 -I -B tests/test-tulip-thermal-service.py
TMPDIR=/dev/shm python3 -I -B tests/test-tulip-product.py
```

The backend fixture uses the actual eleven-zone trip layout and cooling names,
but simulated filesystem values. It checks malformed reads, missing devices,
metadata/binding changes, shutdown hysteresis, transaction rollback, independent
cooling reads and absence of writes under ASan/UBSan. Product tests compare the
catalog and critical trips against both shipped DTBs and check opt-in selection,
init, VINTF and executable labels.

The backend suite passes 12 groups under ASan/UBSan. The service suite passes
18 cases using explicit host Binder API doubles, covering callback reentrancy,
subscription-token races, late initial replay, CPU cooling rejection, independent
critical callbacks during GPU cooling, and exactly-once recovery. These doubles
do not validate Binder transport, parceling, remote death or VTS. To syntax-check
the same service tests against existing generated V3/r1 Binder headers, use
`python3 tests/test-tulip-thermal-service.py --real-ndk-root /path/to/headers`;
the required layout is documented in that script and nothing is downloaded.

Focused native object compilation also passed using real generated frozen V3
headers and Android 17 r1 Binder headers (`frameworks/native` commit
`ae266dcb706d083868578cfedce381ef44488a07`) with `-Wall -Wextra -Werror`. The cached
AIDL compiler's original revision remains unverified; libbase/liblog host headers
are older cached dependencies. This does not establish a target link or Binder
transport behavior. No complete Soong build, policy compilation, VTS, actual
sensor accuracy, physical mitigation or handset operation has been demonstrated.
