# Tulip QSEECom ownership

`tulip-qseecom-ueventd-from-cba306f.patch` applies independently to `cba306f1193095b33c2e7ecd556689bfc54c9bc1`. The only runtime change is `/dev/qseecom 0660 system drmrpc` in `android/device/generic/sdm660/tulip/ueventd.rc`. The existing `shared/device.mk` selects `vendor/etc/ueventd.rc` for `tulip` and `tulip_demo`. Whyred and the control keep their common rules. Driver-5 still requires system UID or privileged root. Group membership alone is insufficient.

The port's saved references under `out/tulip-dec13/` are `ueventd.qcom.rc:130`, `fsuids.h:50,77` (system 1000, drmrpc 1026) and `infinity-common-file_contexts:50` (`u:object_r:tee_device:s0`). **Neither generic device policy directory supplies this node mapping.** The matching full policy must establish the type, label and HAL access under enforcement. This patch adds no grants or policy changes. The baseline bring-up target defaults to permissive. Use the enforcing demo or explicitly enforcing profile for validation.

## Offline checks

From an isolated port tree, set `D` to this directory. Use a matching Android build's target-files ZIP and platform AID header for the final command.

```sh
git apply --check --whitespace=error-all "$D/tulip-qseecom-ueventd-from-cba306f.patch"
git apply "$D/tulip-qseecom-ueventd-from-cba306f.patch"
python3 -I -B tests/test-tulip-product.py
python3 -I -B scripts/check-tulip-qseecom.py "$TARGET_FILES" "$AOSP/system/core/libcutils/include/private/android_filesystem_config.h"
```

Strict apply, isolated replay and reverse check passed. All 10 product tests passed, including Make selection and 12 negative ZIP/header cases. The CLI accepted `reference-fixture.zip` with the saved `fsuids.h` and rejected `generic-fixture.zip` for the missing label. Both ZIPs use synthetic product properties and a synthetic system import.

The checker inspects direct canonical imports, matching device rules, exact split text contexts and literal AID definitions. Nested or unusual imports need separate review. No matching real target-files ZIP was available. Runtime group resolution, actual image contents and compiled policy remain unverified. The generic product requests generic Keymaster and software Gatekeeper. Saved QTI services and policy are reference samples. No installed ROM, kernel build, handset or secure operation was tested.
