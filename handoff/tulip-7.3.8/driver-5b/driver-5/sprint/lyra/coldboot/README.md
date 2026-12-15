# Android 16 SDK enforcing coldboot

**Guest remains blocked.** The SDK property service rejected ueventd's
`ro.cold_boot_done=true` write. The timing line that followed cannot establish
acceptance. `coldboot-evidence.patch` fixes two false positives in the host
checker and reports the denial and wait independently. It changes neither
the guest nor its policy.

## Evidence

* `CURRENT_STATUS.md` lines 79–83 and `docs/TULIP_QEMU_48975614594.txt`
  document the five mounts, root switch, enforcing transition and Ranchu RC
  selection. An init write to `ro.gsid.image_running` failed before the
  coldboot denial. The SDK reported 20 property failures. At 234.171 s the
  coldboot set failed, at 234.213 s ueventd reported elapsed time, and at
  391.181 s init reached the wait action. No acknowledgement followed in the
  documented window. The earlier missing default fstab had already been fixed.
* Saved `out/tulip-738/ueventd.cpp` lines 293–296 call `SetProperty` and log
  elapsed time without checking its return. `property_service.cpp` lines
  169–182, 522–534 and 662–672 check the peer context and resolved property
  type for `property_service set` before the value type check. The observed
  coldboot rejection occurred at that permission check.
* `out/audit-1212/core-init.cpp` lines 168–175, 197–203, 630–633 and 1118–1119
  show the queued action, exact `true` requirement and the two positive wait
  messages. Starting the action alone establishes no progress beyond it.
* The saved references `out/tulip-738/compute_av.c` lines 30–79,
  `selinuxfs.c` lines 789–830 and `services.c` lines 1192–1248 describe the
  userspace access query. The kernel evaluates the supplied policy class
  directly. A missing `property_service` entry in the kernel's internal
  class list alone does not explain this denial. `init.te` line 713 permits
  init to set `property_type` in the reference. Its membership and effective
  permissions in the SDK image remain unverified.

## What would resolve the guest failure

The branch workflow `.github/workflows/bughunt-qemu.yml` selects API 36
`arm64-v8a-36_r02.zip` and records the disk digest. The runner checks for
policy files by path. Neither the reviewed branch nor the saved references
supplied that SDK disk or its selected compiled policy. Establish whether
the matching guest loaded the vendor precompile or compiled split CIL, and
compare the selected binary and property contexts for these two decisions.

| Property | Source type | Target type | Class and permission |
|---|---|---|---|
| `ro.gsid.image_running` | `init` | `gsid_prop` | `property_service set` |
| `ro.cold_boot_done` | `ueventd` | `cold_boot_done_prop` | `property_service set` |

Compare the effective policy decisions, including attributes and constraints,
with the matching guest's SELinux class index, permission bit and returned
access vector. If they disagree, check policy identity and userspace mapping.
If both deny, check the SDK component and policy pairing. Neither outcome is
established here. Keep the enforcing gate, encryption and read-only SDK layout.
The QEMU control does not establish handset progress.

## Host correction and verification

The previous substring check accepted a truncated wait ending at `took ` and
another logger quoting an init action. Both passed with otherwise clean
synthetic evidence. The patch requires a complete init acknowledgement and
keeps every property or AVC denial fatal to the enforcing gate. It also
distinguishes a similarly named property from `ro.cold_boot_done`. The
documented sequence reproduced with synthetic records gives
`COLDBOOT_SET_DENIED=1`, `COLDBOOT_WAIT_ACTION=1`, `COLDBOOT_ACKNOWLEDGED=0`
and fails enforcing, even if a later positive acknowledgement is added.

The two baseline Python files matched both `c5e33b5` and `9be020a9`.
Strict apply, reverse check and byte comparison with the tested files passed.
All 16 selected host tests passed, covering 11 synthetic console tests, four
metadata and fstab tests, and one disposable ext4 lookup test. No guest or
kernel was built or booted. Only the patch and this note are needed for handoff.

With the patch applied, run the two focused regressions from the project root.

```sh
python3 -I -B tests/qemu/test_android_second_stage.py \
  ConsoleEvidence.test_coldboot_denial_after_gsid_and_later_wait \
  ConsoleEvidence.test_coldboot_requires_complete_init_acknowledgement
```
