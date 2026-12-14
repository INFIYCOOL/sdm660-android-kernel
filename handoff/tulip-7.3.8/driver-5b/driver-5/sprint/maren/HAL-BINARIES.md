# Tulip QTI service executables

Run the checker from `sprint/maren` with a target-files ZIP and a separately reviewed build record. The checker reads ZIP members in memory. It never extracts or executes either HAL.

```sh
python3 -I -B check-hal-binaries.py "$TARGET_FILES" "$REVIEW_JSON"
python3 -I -B test-check-hal-binaries.py
```

Exit 0 requires both matches. Exit 1 blocks missing, mismatched, ambiguous or unreadable inputs. Exit 2 indicates incorrect usage. Diagnostics omit fingerprints, digests and member contents.

## Build record

Use a regular ASCII JSON file of at most 16 KiB with exactly the fields below. The example uses placeholders and illustrative ABI choices. Neither service's actual ABI has been established.

```json
{
  "vendor_fingerprint": "<full ro.vendor.build.fingerprint>",
  "keymaster-3-0": {"abi": "arm64", "sha256": "<64 lowercase hex digits>"},
  "gatekeeper-1-0": {"abi": "arm", "sha256": "<64 lowercase hex digits>"}
}
```

Obtain the fingerprint, ABI and SHA-256 of each final packaged executable from independently trusted build evidence. Hash the exact uncompressed file bytes. The checker compares the record with the ZIP. It cannot authenticate the supplied record or establish its independence. Deriving both expected hashes from the candidate ZIP makes the comparison circular.

## Checks

The script reuses [the existing service checker](SERVICES.md) on the same archive, including the single Tulip device property and the init service identities. It requires one matching `ro.vendor.build.fingerprint` across `VENDOR/build.prop` and `VENDOR/etc/build.prop`.

| Service | Exact ZIP member |
| --- | --- |
| `keymaster-3-0` | `VENDOR/bin/hw/android.hardware.keymaster@3.0-service-qti` |
| `gatekeeper-1-0` | `VENDOR/bin/hw/android.hardware.gatekeeper@1.0-service-qti` |

Each member must be a regular Unix file with an execute bit, nonempty and at most 16 MiB. ZIPs that omit Unix mode evidence require separate review. Each digest must match its own entry. The Android PIE profile checks little-endian ELF version 1, `ET_DYN`, program header and segment bounds, a nonzero entry in a file-backed executable load segment and exactly one correctly terminated `PT_INTERP`.

| Record ABI | ELF class | Machine | Interpreter |
| --- | --- | --- | --- |
| `arm` | ELF32 | EM_ARM (40) | `/system/bin/linker` |
| `arm64` | ELF64 | EM_AARCH64 (183) | `/system/bin/linker64` |

This check covers packaged files. Image contents, installed permissions, linker availability, shared dependencies, live service selection, SELinux access and the cause of the HAL failures remain separate questions.

## Synthetic results

All 16 binary identity tests and 11 existing service tests passed. The new suite used generated ELF headers and ZIP entries. It accepted mixed and same-ABI pairs and rejected missing files, wrong build identity, changed bytes, duplicate entries and unsupported modes. With digests updated to match malformed fixtures, the checker still rejected wrong classes, machines, interpreters, truncated segments and invalid entry points.

No real HAL binaries were used. Product verification still requires the matching target-files ZIP and independently established vendor fingerprint, ABIs and SHA-256 values.
