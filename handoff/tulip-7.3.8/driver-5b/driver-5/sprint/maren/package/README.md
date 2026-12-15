# Tulip target-files packaging check

Run this step after producing the final target-files ZIP and before passing that ZIP to the packager. Stop on any nonzero exit. Use Python 3.10 or newer. From the handoff checkout root, run

```sh
MAREN=handoff/tulip-7.3.8/driver-5b/driver-5/sprint/maren
python3 -I -B "$MAREN/package/check-package.py" \
  "$TARGET_FILES" "$STORAGE_JSON" "$BINARIES_JSON" "$REVIEW_JSON" || exit 1
```

Exit 0 means all four checks passed. Exit 1 blocks inconsistent, unsupported or unreadable inputs. Exit 2 indicates incorrect usage. Keep the reviewed inputs stable through packaging. Use the same ZIP that passed the check.

## Independent inputs

- `STORAGE_JSON` is the [storage record](../RETROFIT.md) for the reviewed vendor build, including the reference fstab and init digests and explicit encryption policy.
- `BINARIES_JSON` is the [HAL record](../HAL-BINARIES.md) for the same vendor fingerprint, with an ABI and executable SHA-256 for each QTI service.
- `REVIEW_JSON` is the [preflight review index](../preflight/README.md). Its `target_files_sha256`, `storage_sha256` and `binaries_sha256` fields pin the exact bytes of the ZIP and both records. Supply the index from an independent review. The tool verifies agreement with the index and relies on the caller to establish its authenticity.

The script verifies the three digests before parsing the ZIP. It runs the service, binary and VINTF checks on one open archive. It then stages only `BOOT/cmdline`, `BOOT/RAMDISK/fstab.tulip`, `VENDOR/etc/fstab.tulip`, `VENDOR/etc/init/hw/init.tulip.rc` and `VENDOR/build.prop` using the existing preflight mapping. The preflight compares the staged bytes with the ZIP and checks the retrofit profile. All temporary copies use a private directory under `package/`, which must be writable. The script removes them on normal success or failure.

This checks packaged inputs for the generic single-ramdisk profile. It cannot compare against a separately prepared stage, authenticate provenance, verify final images or establish runtime SELinux enforcement, decryption or HAL startup. Use the [staged preflight](../preflight/README.md) when comparing an external staging tree.

## Handoff and tests

Preserve these paths relative to `sprint/maren/` for the runtime.

```text
package/check-package.py
preflight/check-preflight.py
check-retrofit.py
check-hal-binaries.py
check-services.py
check-vintf.py
```

For synthetic verification include `package/test-check-package.py`, `preflight/test-check-preflight.py`, `test-check-retrofit.py`, `test-check-hal-binaries.py` and `test-check-vintf.py`. From `sprint/maren/package/` run

```sh
python3 -I -B test-check-package.py
```

All 11 tests passed, including a run with only the six runtime scripts relocated into the handoff layout. Tests removed the fixture's manual stage and verified input preservation and temporary cleanup. Negative cases covered mixed builds, changed review records, missing or competing inputs, unsafe archive entries, encryption and SELinux changes, and failures of each component check. Real product artifacts remain unverified.
