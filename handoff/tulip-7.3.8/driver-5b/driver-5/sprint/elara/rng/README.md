# Seeder window RNG metadata

`rng.c` takes one snapshot per invocation. `snapshot ROOT` requires a trusted
sysfs-shaped directory. There is no default root. Directory and driver links
can resolve outside the root, so use self-contained synthetic fixtures here.
The helper reads only the two attributes under `class/misc/hw_random/` and
inspects entries and driver links under `bus/platform/devices/smccc_trng*`.
It never opens an RNG device node, writes sysfs or prints input values.

## Offline verification

Run `sh test.sh` from this directory with a C11 host compiler, POSIX shell
and a linker supporting `--wrap`. The test builds locally with warnings as
errors, creates synthetic trees, injects access denials and checks exact
stdout and empty stderr. It removes the temporary directory on exit.
For a standalone build use `TMPDIR="$PWD" cc -std=c11 -O2 rng.c -o snapshot`.

## Reading a snapshot

| Field | Interpretation |
| --- | --- |
| `availability` | `none` for a readable blank list or lone `none`, `listed` for provider names, `inconsistent` for names mixed with `none`. |
| `selection` | `none` for explicit `none`, `empty` for blank current, `selected` for one name, `inconsistent` for multiple words or a name missing from a readable list. Matching uses whole tokens. If the list is unreadable, `selected` reflects only `rng_current`. |
| `smccc_platform` | `present` for one or more matching entries, `absent` after a complete scan with no matches. |
| `smccc_binding` | `bound` for a driver symlink resolving to a directory, `unbound` for no link on an existing device, `inconsistent` for a dangling or malformed link or vanished device. `mixed` aggregates different results across devices. `none` means no matching entry and `unknown` means the scan was unavailable. |

`missing` indicates a missing path component. `denied` indicates access
refusal. `error` covers other failures, including an attribute containing a
NUL or reaching the 4096-byte limit. Exit 0 means a line was emitted, even
when fields report failures. Bad arguments return 2 without output.

## Compare within one boot

Keep phase and monotonic time separately from each four-field line. Compare
the snapshot immediately before setup with one immediately after the initial
read failure and a later one. A synthetic sequence in that order follows.

```text
availability=none selection=none smccc_platform=absent smccc_binding=none
availability=none selection=none smccc_platform=present smccc_binding=unbound
availability=listed selection=selected smccc_platform=present smccc_binding=bound
```

The first two samples support initial absence of a selected provider.
The third supports investigating registration or selection timing. A parked
seeder may still need a retry. `listed` with `none` points to selection or
initialization. If already selected at failure, correlate the seeder's source,
open versus initial read versus reseed, byte count and errno separately.
Missing or denied metadata leaves the corresponding observation unresolved.

Reads are sequential. Repeat inconsistent observations because registration
can race the sample. Binding alone cannot establish registration or identify
the selected provider. These fields cannot establish firmware support, the
cause of `ENODEV`, successful reads, entropy quality or seeding success.
