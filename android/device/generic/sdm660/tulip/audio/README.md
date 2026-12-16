# Tulip primary PCM audio

The device tree supplies `audio.primary.tulip` for `tulip`, `tulip_demo` and
`lineage_tulip`.
The existing HIDL service loads the vendor library from `lib[64]/hw`.
The library reads `/vendor/etc/audio.tulip.xml` using `ro.product.device`.
Use a single provider. A separate AOSPM `external/tinyhal` checkout adds
legacy `Android.mk` files blocked by the target Android build.

## Source

[AOSPM's local manifest](https://github.com/aospm/android_local_manifests/blob/512efbf943f9bad06faa9a536a20f1655e2426b3/aospm.xml#L10)
identifies [tinyhal](https://github.com/aospm/tinyhal/tree/afe03d8267af7fcb003ff9348059c229e1cb03d1).
This import uses commit `afe03d8267af7fcb003ff9348059c229e1cb03d1` under
Apache-2.0. `LICENSE` and `include/tinyhal/audio_config.h` are unchanged.
The two C files retain the upstream paths and copyright notices.

| Upstream file | Original Git blob |
| --- | --- |
| `audio/audio_hw.c` | `59d6dcb826cadc420227a60132a876ca6288cce8` |
| `configmgr/audio_config.c` | `42e80371aa07a2446d8ad63c4cfd458b44171bb6` |
| `include/tinyhal/audio_config.h` | `fc502f226cf9552eb35dcab1cd49e30284e15f00` |
| `LICENSE` | `d645695673349e3947e8e5ae42332d0ac3164cd7` |

The Soong module builds the PCM HAL and configuration manager together,
using the target Android headers and `libtinyalsav2`. The port removes unused
locals, the test harness include and an old effect header workaround.
It handles optional global routes, default input sources and failed PCM
opens. Playback reports PCM failures and reopens the stream on the next
write. Microphone mute is atomic across binder and capture threads.
It suggests the primary profile for incompatible stream requests.
Capture uses one hardware period per resampler read and clears retained
frames on restart. Buffer queries use the same 16-frame rounding before
and after the first read. Keep the pre-route defaults in `audio_hw.c` in
sync with the two XML streams.

## PCM and mixer choices

The primary policy requests 48 kHz stereo PCM16 playback. Tinyhal writes
those samples directly. The SDM660 [machine driver](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/sound/soc/qcom/sm8250.c#L58-L72)
fixes the back end at 48 kHz stereo S16_LE. The capture front end accepts
mono. Tinyhal resamples it for lower microphone client rates.
[Q6ASM](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/sound/soc/qcom/qdsp6/q6asm-dai.c#L426-L436)
sets a 480-frame step for both period and buffer size. One step gives
10 ms per period and four periods give 40 ms per ring. Each period is
1,920 bytes out or 960 bytes in.

The existing mixer paths follow [Tulip UCM](https://github.com/sdm660-mainline/alsa-ucm-conf/tree/78ec8cea82189cc9e110fc5bc64497f4b88b77a5/ucm2/Xiaomi/tulip).
Playback uses PCM 0 and capture uses PCM 1. Both microphones use the
[pinned driver's `LPI_MI2S_TX_3` name](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/sound/soc/qcom/qdsp6/q6routing.c#L341).
Card 0 remains a device assumption. This configuration covers the local
PCM routes. The product's Audio 7.0 policy declares the legacy device API
2.0 and exposes the four playback and two input paths. It supplies no SCO
or echo reference backend. Bluetooth audio has its own policy module.

## LineageOS 24 validation

The [Android 17 audit](../../../../../../docs/LINEAGEOS_24_PORT.md)
retains HIDL Audio 7.0 / Effects 7.0 and legacy primary device API 2.0.
Bluetooth Audio uses the separate upstream AIDL v6 implementation loaded by
the existing audio service; its software backend shares the AIDL session library.
The pinned framework still supports this combination. Production C sources
compiled for ARM and ARM64 API 37 with pinned Lineage headers; relocatable
linking and `HMI` export checks passed. Both policy schemas and simulated
six-route playback/capture checks passed under ASan/UBSan, including nine
capture rates, mute clearing and PCM write failure recovery. Final vendor
shared-library linking, VTS and physical audio remain unverified.
