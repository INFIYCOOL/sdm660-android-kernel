# Tulip vendor image and SELinux preflight

Run from `sprint/maren/installed/` in the driver-5b handoff. Pass the same four inputs as the [package preflight](../package/README.md), followed by the matching platform AID header. Use a trusted Android `checkfc` and host `libselinux`.

```sh
python3 -I -B check-installed.py "$TARGET_FILES" "$STORAGE_JSON" "$BINARIES_JSON" "$REVIEW_JSON" \
  "$AOSP/system/core/libcutils/include/private/android_filesystem_config.h" \
  --checkfc "$ANDROID_HOST_OUT/bin/checkfc" --libselinux "$LIBSELINUX"
```

Exit 0 requires all checks to pass. Exit 1 blocks missing tools, missing inputs, inconsistencies and unsupported formats. Exit 2 indicates incorrect usage. No partial success is printed. The branch needs its existing `scripts/check-tulip-qseecom.py`, the [image helper](../IMAGE.md) and the [package dependencies](../package/README.md). The script uses a private temporary directory here. `debugfs` reads the ext4 image without mounting it. Sparse images also require `simg2img` and space for the expanded image.

## What the result covers

The checker verifies the review index's SHA-256 values for the archive and both records before processing one open ZIP. It runs the service, HAL binary, VINTF and storage checks, including the vendor fingerprint, reviewed encryption settings and enforcing boot argument restrictions. It then reads `IMAGES/vendor.img` from that ZIP. There is no separate image or policy input.

The image helper checks the QSEECom import, rule, AIDs, vendor properties, contexts and legacy rule location. It resolves `/dev/qseecom` as a character device to `u:object_r:tee_device:s0` with host libselinux. The packaged `VENDOR/etc/selinux/precompiled_sepolicy` must match the image byte for byte. Android `checkfc` must accept the combined text contexts against that binary. Competing packaged ODM policy or a vendor image copy under `/odm/etc/selinux` blocks this profile.

The entry point also compares the vendor fstab, init scripts, both QTI executables and vendor VINTF declarations against their image copies. Each executable needs an execute bit. These are selected file comparisons. The checker does not enumerate every image-only file or inspect other partition images. It relies on the caller to establish the provenance of the review index, platform header and host tools.

## Product evidence still missing

The branch lacks a matching target-files ZIP with the Tulip vendor image, selected boot and vendor files, split contexts and compiled policy. The independent storage and HAL records, reviewed digest index, matching AID header and Android `checkfc` are also needed for a product result. Kernel CI cannot establish which policy Android selects, whether it runs enforcing, whether the HAL domains can access QSEECom or whether userdata decrypts. `checkfc` tests context validity against a policy and does not establish those runtime facts.

## Synthetic verification

```sh
LIBSELINUX="$LIBSELINUX" python3 -I -B test-check-installed.py
```

The suite uses the existing preflight fixtures, `mkfs.ext4`, `debugfs`, `img2simg`, `simg2img` and host libselinux. It supplies synthetic policy bytes to a test-only substitute that checks the exact policy and contexts arguments. The substitute exercises acceptance, rejection and missing-tool handling. Real compiled-policy validation remains pending.

All 17 tests passed in a temporary copy of the branch handoff layout. The host library matched the SHA-256 recorded in `sprint/verify.py`. The tests covered raw and sparse images, missing tools and policy, mixed references, permissive boot arguments, wrong AIDs, conflicting rules, mismatched policy bytes, an image-only ODM policy, missing execute bits and vendor files differing from the archive. To reproduce the run with the saved host library, set `LIBSELINUX` to the absolute path of `out/tulip-dec13/libselinux.so.1` in the port workspace.
