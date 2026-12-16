# Tulip Freedreno EGL and GLES

LineageOS 24 / Android 17 uses the authenticated 20250929 package pinned by
Android 17 r1 DragonBoard. Its eight graphics libraries and MIT notice match
the previously inspected 20250311 inputs byte for byte. ARM/ARM64 symbol probes
against pinned Lineage `libui` declarations and EGL suffix-loader controls passed. This does not
establish final vendor ELF linkage or physical rendering; see the
[Android 17 audit](../../../../../../docs/LINEAGEOS_24_PORT.md).

Run the preparation step before Soong scans the source tree. It needs Python 3
and `patchelf` on the host PATH (tested with 0.17.2). From this directory use

```sh
curl --fail --location --output extract-linaro_devices-20250929.tgz https://releases.devboardsforandroid.linaro.org/vendor-packages/20250929/extract-linaro_devices-20250929.tgz
python3 -I -B prepare.py extract-linaro_devices-20250929.tgz
```

The archive SHA-512 comes from [Android 17 r1 DragonBoard](https://android.googlesource.com/device/linaro/dragonboard/+/android-17.0.0_r1/vendor-package-ver.sh).
`prepare.py` verifies the archive before parsing it, reads the eight ARM and
ARM64 libraries and their MIT notice without running the self-extractor, and
publishes them together with `Android.bp` under `prebuilt/`. The upstream
makefile selects only db845c and sm8x50. The generated Soong modules use the
existing SDM660 namespace. An existing output directory is left intact.

The Linaro EGL and GLES libraries have unsuffixed internal names. The script
sets each SONAME to the installed filename so Android can check it. Gallium
is copied byte for byte. These libraries link to `libgallium_dri.so` directly.
They do not require a separate `libglapi.so`. The product uses the `mesa`
suffix for Android's [EGL loader](https://android.googlesource.com/platform/frameworks/native/+/android-17.0.0_r1/opengl/libs/EGL/Loader.cpp).

Check both `vendor/lib` and `vendor/lib64` in the finished target files for
`libgallium_dri.so` and the `egl/` libraries `libEGL_mesa.so`,
`libGLESv1_CM_mesa.so` and `libGLESv2_mesa.so`. Keep ELF dependency and
symbol checks enabled against the actual vendor libraries, especially
`libui.so`. An enforcing device boot still needs to demonstrate successful
driver loading, a connected primary display, composition and frame presentation.
