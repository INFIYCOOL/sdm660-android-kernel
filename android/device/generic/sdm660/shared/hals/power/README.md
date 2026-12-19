# sdm660 power HAL (experimental, default off)

AIDL `android.hardware.power` V4 service with no userspace boost or hint
session implementation: `setBoost`/`createHintSession` return
`EX_UNSUPPORTED_OPERATION`, and only NORMAL, LOW_POWER and
SUSTAINED_PERFORMANCE modes are advertised (accepted as no-ops because the
kernel owns cpufreq and idle-state decisions).

Enabled only with `TULIP_EXPERIMENTAL_POWER=true`. It is not selected by
default because no mode has a verified userspace action yet; advertising
support without acting would hide missing functionality. Soong has not
built this HAL in this tree, and no target has run it.
