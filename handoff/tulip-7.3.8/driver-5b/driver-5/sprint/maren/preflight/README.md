# Tulip offline preflight

Run from `driver-5/sprint/maren/preflight/` with Python 3.10 or newer. Keep the inputs stable throughout the check.

```sh
python3 -I -B check-preflight.py "$TARGET_FILES" "$STAGE" "$STORAGE_JSON" "$BINARIES_JSON" "$REVIEW_JSON"
python3 -I -B test-check-preflight.py
```

Exit 0 means all four checks passed on one set of inputs. Exit 1 blocks missing, ambiguous, unreadable or incompatible inputs. Exit 2 indicates incorrect usage. The wrapper prints one result. It uses a temporary directory here for private copies of the two records and the five compared text files. It reads the archive through one file handle and never runs its contents.

## Evidence for one build

Use the original [storage record](../RETROFIT.md) and [HAL binary record](../HAL-BINARIES.md). Both must name the same `ro.vendor.build.fingerprint` from `VENDOR/build.prop`. The HAL checker runs the [service identity check](../SERVICES.md) before validating the two packaged executables. The [manifest check](../VINTF.md) reads the base and fragments from the same open ZIP.

`REVIEW_JSON` is an independently supplied index that identifies one approved combination of files, including builds that reuse a fingerprint. Use an ASCII JSON object with exactly these three unique fields. Replace each placeholder with 64 lowercase hexadecimal digits for the SHA-256 of the entire indicated file, including its original formatting.

```json
{
  "target_files_sha256": "<target-files ZIP digest>",
  "storage_sha256": "<storage JSON digest>",
  "binaries_sha256": "<HAL binary JSON digest>"
}
```

The wrapper compares these digests and validates both records against the package. It cannot authenticate the index. Generating a fresh index over candidate inputs removes independent evidence of which files were reviewed together. Repacking an archive or reformatting either record changes its digest.

## Staged inputs

Each staged file must match the indicated uncompressed ZIP member byte for byte. The retrofit checker runs on a snapshot of those same bytes. The wrapper also checks the original stage for competing selections.

| Under `STAGE` | Target-files member |
| --- | --- |
| `cmdline` | `BOOT/cmdline` |
| `root/fstab.tulip` | `BOOT/RAMDISK/fstab.tulip` |
| `vendor/etc/fstab.tulip` | `VENDOR/etc/fstab.tulip` |
| `vendor/etc/init/hw/init.tulip.rc` | `VENDOR/etc/init/hw/init.tulip.rc` |
| `vendor/build.prop` | `VENDOR/build.prop` |

This wrapper supports the generic single-ramdisk layout above. Other fstab, command line, bootconfig or `init.tulip.rc` candidates in the scanned boot, root, vendor, ODM and system trees block selection. A second vendor property file at `VENDOR/etc/build.prop` also blocks. Each selected text file is limited to 256 KiB. The original checker limits apply.

## Verification and limits

All 15 synthetic tests passed. Two builds sharing a fingerprint passed individually. Swapping any one of the five arguments failed. The suite also tested conflicting reference fingerprints, mixed stage and package inputs with a regenerated index, a byte change in each staged file, and independent failures of storage, service, binary and manifest checks.

Only the five named staged files are compared. The wrapper cannot determine whether identical bytes originated in different builds. The index binds the archive as supplied. Final image contents, bootloader selection, LP extents, AVB, Android manifest merging, SELinux enforcement, HAL startup and decryption remain unverified. No real build or handset was used.
