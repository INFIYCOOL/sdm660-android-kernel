# Tulip post-module RNG diagnostic

**The existing read-only launcher finishes too early.** `tulip-rng-window.patch` adds one opt-in snapshot to AOSP first-stage init after its module loader returns and before hibernation resume or first-stage mounts. This is the first suitable point in the saved Android boot path. The snapshot can establish early provider status. Seeder-time status still needs a separate measurement.

## Integration and timing

Paths below refer to the port's source files and saved references. The patch targets `init/first_stage_init.cpp` relative to AOSP `system/core`. The reviewed copy is `out/android-first-stage/first_stage_init.cpp` with SHA-256 `6cb3624633c823f3dfd37700ac7adebb9c47c7f808dbdfde267b24e0deb7fd1f`.

1. `tests/tulip-early-log/init.c` lines 190–225 and 232–279 show the `TULIP_QCOM` launcher restoring Android init, mounting its temporary sysfs, checking the controller and partition identities, setting `force_ro` and verifying the disk and five partitions. It detaches `/sys` and execs Android as PID 1. It never loads these modules. A waiting launcher would delay the loader itself.
2. Android first-stage init mounts its own `/sys` and selinuxfs at lines 369–370, sets up kernel logging at 414–424 and runs `LoadKernelModules` at 443–453. Lines 225–289 show that success can include zero modules. The loader can also return a count after a partial failure. The patch preserves the existing failure and timing paths and only samples on normal boot after success with a positive module count.
3. `android/device/generic/sdm660/tulip/modules.early` lines 1–3 and `scripts/stage-tulip-early-modules.py` lines 14 and 108–111 put `rng-core`, `arm_smccc_trng` and `qcom-rng` first in `modules.load`. The reference `out/tulip-dec13/full-set/lib/modules/7.3.8-sdm660+/modules.dep` lines 2 and 39 name `rng-core` as both drivers' dependency. `out/tulip-dec13/neutron/sdm660_android_defconfig.built` lines 2755–2762 configure all three as modules. List order alone cannot prove completion or probe success.
4. The hook requires `1` in `/sys/block/mmcblk0/ro` and the `ro` attributes of p5, p53, p60, p64 and p61. It requires `live` in `/sys/module/{rng_core,arm_smccc_trng,qcom_rng}/initstate`. A missing, denied or unexpected prerequisite produces only a fixed skip reason. The launcher retains responsibility for enforcing the storage guard. The hook cannot repair or override a failed guard.

## Scope and output

Enable `-DTULIP_RNG_WINDOW=1` only for the first-stage init translation unit of the read-only diagnostic. The default omits the reader. The hook uses the existing kernel logger, restores `errno`, opens sysfs read-only and closes its descriptors. It never opens an RNG device, prints provider names, creates a worker, changes module order or changes any mount, SELinux setting, encryption policy or storage flag.

`out/audit-1212/genfs_contexts` lines 124 and 148 give the reference default `sysfs` label and `sysfs_hwrandom` for `/devices/virtual/misc/hw_random`, the target of the class link. The AOSP reference executes `selinux_setup` later at lines 559–565. This hook runs under first-stage PID 1 before that handoff. These sources do not establish live UID/GID, mode, selected labels or later access by `prng_seeder`. The patch leaves ownership and policy intact.

An illustrative synthetic kernel message follows. The two times bracket the sequential metadata reads using Android's boot clock in microseconds.

```text
tulip-rng-v1 phase=post-modules begin_us=120000 end_us=120084 availability=none selection=none smccc_platform=present smccc_binding=unbound
```

The four fields follow [Elara's definitions](../../elara/rng/README.md). Missing and denied reads stay distinct. Module readiness, driver binding, provider selection and successful random reads are separate observations. Deferred probe can change the results before seeder setup. A missing line is inconclusive. No evidence here establishes firmware support, entropy quality, a seeder result or the cause of `ENODEV`.

## Packaging dependency

The current SDK route pins the ramdisk and original init at `scripts/make-tulip-android-image.sh` lines 35 and 61. `scripts/make-tulip-early-log.py` lines 31–45, 51–55 and 76–94 pin the previous image or preserve the supplied Android init. A launcher refresh alone cannot include this change. Integration needs a separately reviewed static ARM64 diagnostic init and matching ramdisk with their own verified digests. Retain the original pins, signed modules, guarded launcher, enforcing boot configuration and all existing image checks. `scripts/verify-bootimg.py` lines 66–83 check ELF structure and static linking only. No matching Android build or instrumented image was produced.

## Portable verification

From this directory run the following with Python 3, GNU patch, a C++17 compiler and a linker supporting `--wrap`.

```sh
python3 -I -B test-window.py
CXX=clang++ python3 -I -B test-window.py
```

The standalone tests need `test-window.py`, `mock.cpp` and `tulip-rng-window.patch`. They apply and reverse the patch without offsets or fuzz against the saved source excerpts. They compile the patched loader block and reader with host substitutes for Android logging, time and loading. File access is redirected into synthetic trees. The mock fatal logger records the branch and returns for assertions. The Android fatal path is unchanged.

For full source replay and regeneration verification, keep `make-patch.py`, `window.h.in` and sibling `sprint/elara/rng/rng.c` in the handoff layout and supply the original reference.

```sh
python3 -I -B test-window.py "$FIRST_STAGE_INIT_CPP"
```

All nine cases passed with GCC on the full-source replay and Clang on the portable excerpts. Regeneration matched the published patch byte for byte. The tests cover disabled builds, failed and empty loads, other boot modes, all module and storage guards, missing sysfs, access denials, malformed metadata and provider and binding states. Only the isolated C++ block and helper were host-compiled. Android compilation, actual sysfs availability, timing and log delivery remain unverified.
