# Historical Android SDK QEMU result · 31 December 2026

This report records already-completed GitHub Actions run
[`52829815521`](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/52829815521)
on source commit `b85edab`. It is an Android SDK userspace/emulator result, not
a physical Tulip boot. Per `AGENTS.md`, do not repeat or dispatch Android
ROM/userspace-image builds locally or in GitHub Actions.

## Result

- Debug kernel configuration/build (KASAN, lockdep, atomic-sleep checks): **passed**.
- Kernel-only QEMU feature test: **passed**.
- Disposable physical, logical-system and mixed first-stage image/mount checks:
  **passed**.
- SDK/API 36 Android second-stage check with enforcing SELinux and no AVCs:
  **failed**.

Second-stage observations: all five SDK partitions (`product`, `system`,
`system_dlkm`, `system_ext`, `vendor`) were read; root switched to `/system`;
second-stage init started; SELinux policy loaded and transitioned to enforcing;
`ro.cold_boot_done=true` was acknowledged. No fatal init/panic was recorded
during the observation window.

The first AVC was:

```text
[  230.175718] audit: type=1400 audit(228.704:4): avc: denied { write } for pid=29 comm="kdevtmpfs" name="/" dev="devtmpfs" ino=1 scontext=u:r:kernel:s0 tcontext=u:object_r:device:s0 tclass=dir permissive=0
```

There were **92** `avc: denied` records, all repeated `kdevtmpfs` writes to the
devtmpfs root with the same kernel-to-device-dir context. This QEMU run loaded
the SDK platform/vendor policy; the local product policy file
`android/device/generic/sdm660/shared/sepolicy/kernel.te` does not establish
that the policy used by this SDK guest contains the rule. Do not claim that
the local product policy fixed the SDK denial and do not suppress the AVC in
the judge.

Final milestones from the run's `out-qemu/second-stage-result.txt`:

```text
FIRST_STAGE_MOUNTS_PASS=1
SECOND_STAGE_ENTERED=1
SELINUX_POLICY_LOADED_AND_ENFORCING=1
NO_UNHANDLED_PROPERTY_DENIALS=1
NO_AVC_DENIALS=0
COLDBOOT_ACKNOWLEDGED=1
SERVICE_MANAGER_READY=0
ZYGOTE_STARTED=0
SYS_BOOT_COMPLETED=0
Required milestone enforcing: FAIL
```

The complete console and first-stage logs remain in the seven-day CI artifact
`qemu-bughunt` for run `52829815521`; no Android images or SDK partitions were
downloaded to the workstation. The run did not use the user's Infinity-X ZIP
and is not evidence for that ROM or for hardware.
