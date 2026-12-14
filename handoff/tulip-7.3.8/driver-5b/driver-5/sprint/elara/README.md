# Tulip driver-5 compile gate

`driver-5-compile-from-cba306f.patch` adds only `.github/workflows/check-tulip-qseecom.yml`. Apply from the port root on `cba306f` after `../../driver-5-from-cba306f.patch` (relative to this README). The workflow requires the candidate in the selected revision. Manual dispatch requires the workflow on the default branch.

```bash
d="$(git rev-parse --show-toplevel)/handoff/tulip-7.3.8/driver-5b/driver-5"/sprint/elara
git apply --check "$d/driver-5-compile-from-cba306f.patch"
git apply "$d/driver-5-compile-from-cba306f.patch"
```

The read-only job creates `linux-clang`, uses `scripts/prepare-kernel.sh` and `scripts/setup-neutron-clang.sh`, and compares all four staged files. Both ordinary builds share `configs/sdm660_android_defconfig`, which omits `TULIP_QSEECOM`. Patch 0018 defaults it to `n`. CI requires an explicit unset line before enabling only that option in the generated `.config` and requiring `y` after `olddefconfig`. Both states must pass the repository storage check and Clang, SELinux, dm-crypt, SCM, QSEECom and compat checks.

The job requires fresh, nonempty `drivers/firmware/qcom/qcom_scm.o` and `drivers/misc/tulip-qseecom.o` and logs their hashes. No image, upload or release step.

## Offline results

- Strict `git apply --check` passed on `cba306f`. Isolated replay after driver-5 and reverse check passed. The candidate itself emitted its documented nested whitespace warnings.
- PyYAML parsing, trigger and permission checks, path checks and `bash -n` passed. `actionlint` and `shellcheck` were unavailable.
- All 22 fixture cases passed using simulated preparation, Neutron, Kconfig and make with the real storage checker. One success and 21 rejections covered missing or mismatched inputs, reused trees, incorrect config states, setup/build errors and stale, missing or empty objects.

No CI dispatch or kernel build ran. Real Kconfig resolution and compilation remain pending. Object compilation alone cannot establish link, boot or secure-world behavior.
