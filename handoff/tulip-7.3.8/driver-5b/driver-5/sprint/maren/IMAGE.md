# Tulip vendor image and file label

**Installed product evidence is still missing.** Neither project checkout contained a matching target-files ZIP, vendor image or compiled Tulip policy. The saved references establish the intended rule and label only. This host also lacks Android `checkfc`.

## Offline verification

Run from this folder with a matching Tulip target-files ZIP, its Android platform AID header and the Android host tools. `check-image.py` uses the first patch's checker under `scripts/`. It reads ext4 through `debugfs` without mounting the image. Sparse input also needs `simg2img`. Temporary files stay in this folder.

```sh
python3 -I -B check-image.py "$TARGET_FILES" "$AOSP/system/core/libcutils/include/private/android_filesystem_config.h" \
  --checkfc "$ANDROID_HOST_OUT/bin/checkfc" --libselinux "$LIBSELINUX"
```

1. Check the Tulip product property, system import, unique vendor rule `0660 system drmrpc`, exact `tee_device` entry and Android IDs using the first patch.
2. Compare the vendor ueventd file and vendor file contexts byte for byte with `IMAGES/vendor.img` from that ZIP. Check both vendor build property paths and the legacy `/vendor/ueventd.rc` for consistent presence and contents.
3. Use host `libselinux` to resolve `/dev/qseecom` as a character device against the combined packaged text contexts. Require `u:object_r:tee_device:s0`.
4. Compare the vendor precompiled policy to its image copy. Run Android `checkfc` on that binary and the combined contexts. Missing inputs, errors and disagreements return a nonzero status. A policy built at boot or supplied by ODM requires separate validation.

The scope is a build artifact. Android can choose a different policy at boot. System, system_ext, product and ODM contexts come from ZIP text entries, with no independent image comparison for those partitions. Host lookup does not establish the live node label. Establish installed build identity, actual policy selection, enforcement, node attributes and HAL access separately. No handset operations ran.

## Local results

```sh
LIBSELINUX="$PORT/out/tulip-dec13/libselinux.so.1" python3 -I -B test-check-image.py
```

Twelve tests passed with synthetic ext4 images and the saved host library. They cover raw and sparse input, same-size permission and label changes, an incorrect device class, a policy mismatch, absent system import, legacy overrides, vendor identity and missing policy or validation tool. The policy placeholder tests only the failure paths. Real binary policy validation remains open.

The earlier checker reported a vendor rule match when only the image contained a conflicting `/vendor/ueventd.rc`. The synthetic run then stopped at the missing policy. This matters because shared `device.mk` sets shipping API 29 and saved `out/tulip-738/ueventd.cpp` lines 310–321 include legacy configurations for first API levels below 33. `test_image_only_legacy_rule` now requires rejection before reporting a match. The reverse discrepancy and image-only or altered vendor properties also fail. The absence check recognizes the English `debugfs` missing-file diagnostic tested here. Other errors stop the comparison.

## Generic HAL manifest

Local Make expansion for `tulip` and `tulip_demo` selects `device/generic/sdm660/shared/manifest.xml`. Its Keymaster 3.0 default instance agrees with the generic package request. `shared/device.mk` also requests software Gatekeeper 1.0, but the base XML contains no Gatekeeper declaration. [Check the merged manifest and module fragments](VINTF.md) before drawing conclusions about package completeness. No evidence connects those generic requests to the installed QTI services.
