# Tulip retrofit storage check

Run from `sprint/maren` on a stable, complete staging snapshot before packaging. Stop on any nonzero status. Exit 0 means the supplied inputs agree with this generic Tulip profile and the supplied review record. Exit 1 means blocked. Invalid CLI usage exits 2.

```sh
python3 -I -B check-retrofit.py "$STAGE" "$REVIEW_JSON" || exit 1
```

## Selected build inputs

Supply regular ASCII files with LF line endings, up to 256 KiB each. Preserve the selected bytes and directory structure. The checker reads these paths under `$STAGE`.

| Path | What is checked |
| --- | --- |
| `cmdline` | Single effective line for generic Tulip, `androidboot.hardware=tulip`, `androidboot.boot_devices=soc@0/c0c4000.mmc` and `androidboot.super_partition=system`. Only known board arguments and compatible suffix or enforcement settings are accepted. Duplicates, permissive settings and separate `bootconfig` block. |
| `root/fstab.tulip` and `vendor/etc/fstab.tulip` | Both must match byte for byte and satisfy the profile below. Additional `fstab.*` in the checked ramdisk, vendor, ODM and system locations block selection. |
| `vendor/etc/init/hw/init.tulip.rc` | Exactly one `mount_all /vendor/etc/fstab.tulip --early` under `on fs`, followed by one `mount_all /vendor/etc/fstab.tulip --late` under `on late-fs`. A Qualcomm fallback, another trigger or extra mount pass blocks. |
| `vendor/build.prop` | Unique properties including `ro.product.vendor.device=tulip` and a Tulip `ro.vendor.build.fingerprint`. |

The checker uses the exact source, filesystem and flag strings from the generic `fstab.retrofit-f2fs` profile. It requires first-stage read-only logical ext4 `system`, `system_ext`, `product`, `vendor` and `odm`, ext4 `/metadata` on `logdump`, F2FS `/cache`, late F2FS `/data` on `userdata` with quota and file encryption, and the removable storage entry. The physical demo, read-only diagnostic, `formattable`, unexpected rows, duplicate mounts and altered flags fail. Preserve any additional security or verification options on other products and review that profile separately.

## Independent build evidence

`$REVIEW_JSON` is a separate JSON object with exactly six unique string fields. Obtain it from an independent review of the matching reference build, including the effective encryption policy. The digest fields use lowercase SHA-256 of the original bytes, including comments and line endings.

| Field | Required evidence |
| --- | --- |
| `vendor_fingerprint` | Full vendor fingerprint from the reviewed Tulip build, equal to the staged value |
| `fstab_sha256` | Reference digest for both copies of `fstab.tulip` |
| `init_sha256` | Reference digest for `init.tulip.rc` |
| `fileencryption` | `aes-256-xts:aes-256-cts:v2+emmc_optimized` |
| `metadata_encryption` | `absent` only when the matching build explicitly establishes no userdata metadata encryption |
| `keydirectory` | `absent` only when the matching build explicitly establishes no metadata key directory |

Silence in the fstab and a mounted `/metadata` provide no evidence for either `absent` assertion. Unknown, missing or conflicting values block the check. If the matching product requires metadata encryption or a different key location, preserve that policy and treat this generic profile as incompatible.

The checker compares the record without authenticating it. Generating the record from the staged files would make the comparison circular. The synthetic tests do this only to construct controlled cases. The caller must establish reference provenance and completeness of the selected inputs. The checker reads the named init file only. It does not resolve imported scripts, device-tree overrides, alternate boot sources or the final signed images. See [storage gaps](storage-gaps.md) for LP geometry, persist, AVB, enforcement and runtime encryption dependencies.

## Synthetic verification

```sh
python3 -I -B test-check-retrofit.py
```

All 19 tests passed. Two valid synthetic selections passed the CLI. Negative cases included physical and mixed layouts, missing or duplicate logical volumes, conflicting boot settings, wrong early or late init selection, ambiguous continuations, destructive userdata flags and mismatched encryption evidence. Identical copies failed when the reviewed digest differed. An updated digest also failed to excuse an incompatible userdata row or init selection.

No matching product snapshot or independent policy record was available. Real packaging compatibility, filesystem health and decryption remain unverified.
