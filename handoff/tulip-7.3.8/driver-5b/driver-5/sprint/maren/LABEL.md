# QSEECom file-label prerequisite

## Finding

The saved Tulip reference `out/tulip-dec13/infinity-common-file_contexts:50` maps `/dev/qseecom` to `u:object_r:tee_device:s0`. The generic port has no exact `/dev/qseecom` entry in either `shared/sepolicy/file_contexts` or `tulip/sepolicy/file_contexts`. Its `android/device/generic/sdm660/tulip/BoardConfig.mk` adds `device/generic/sdm660/tulip/sepolicy`; its shared board config adds the shared policy directory. A make expansion check confirmed `tulip` and `tulip_demo` select the Tulip directory once, while `whyred` does not. No additional policy directory is needed for a Tulip-specific file-context rule.

The saved policy fragments include `out/tulip-dec13/aosp-file.te` and `out/tulip-738/public-init.te`. Neither declares `tee_device`. The port has no matching `system/sepolicy/public/device.te`, frozen public API snapshot or generated public policy showing the type. **Public availability remains unknown.** I held `label.patch` pending that evidence.

## Offline prerequisite check

`check-label.py` evaluates the local board makefiles and searches the selected public policy for one explicit `tee_device` declaration with `dev_type`. Run it here using the Android source revision selected for the product.

```sh
TMPDIR="$PWD" python3 -I -B check-label.py "$(git rev-parse --show-toplevel)/android" "$AOSP/system/sepolicy"
```

For a frozen public API, set `POLICY_API` to the version selected by the build.

```sh
TMPDIR="$PWD" python3 -I -B check-label.py "$(git rev-parse --show-toplevel)/android" "$AOSP/system/sepolicy" --api "$POLICY_API"
```

The check reads literal declarations and uses a simple check for enclosing macro calls. It cannot expand m4 or resolve separate attribute assignments. For conditional or indirect definitions, inspect the generated public policy for the selected API. Once visibility is established, check for existing mappings before adding the exact entry to Tulip's `sepolicy/file_contexts`. Validate the enforcing product policy and rerun the first patch's target-files check. HAL access still needs separate evidence.

## Validation and limits

`TMPDIR="$PWD" python3 -I -B test-check-label.py` passed seven tests covering a public declaration, private-only evidence, missing `dev_type`, absent sources, conditional and duplicate declarations, and snapshot selection. The check against `replay/android` and the port's `out/tulip-dec13` selected the expected directories and exited 1 for missing `public/*.te`. The first patch, README and both fixture ZIPs retained their SHA-256 hashes. No product policy was compiled.
