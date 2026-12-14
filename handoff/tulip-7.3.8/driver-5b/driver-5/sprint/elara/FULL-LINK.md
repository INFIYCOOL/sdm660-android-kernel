# Optional Neutron link check

Apply `full-link-after-ci-v2.patch` after `sprint/rowan/driver-5b-from-cba306f.patch` and `sprint/elara/ci-v2.patch` on `cba306f`. Only `.github/workflows/check-tulip-qseecom.yml` changes. The original CI v2 patch is intact.

The manual workflow defaults to the 30-minute ABI and object checks. Setting `full_link=true` allows 90 minutes. After the existing two object checks it requires a fresh `make vmlinux` in the same Neutron tree. It rechecks the generated configuration and verifies an AArch64 executable or position-independent ELF with defined text symbols `tulip_ioctl` and `tulip_km_version`. Both callbacks have their addresses taken in driver-5b. Update the checks if these functions are renamed or link-time optimization changes their names. The job logs hashes and publishes nothing.

## Offline verification

From `sprint/elara`, run `python3 -I -B check-full-link.py`. This uses `check-ci-v2.py`, the read-only port checkout, its saved Xiaomi UAPI header and `out/tulip-dec13/unicode-kernel/sdm660_android_defconfig.built`. Host tools include Git, PyYAML, Bash, Clang, LLD, `llvm-readelf` and `llvm-nm`.

Strict forward and reverse patch checks, byte restoration, YAML, Bash and 18 workflow cases passed. The test substitutes Kconfig, the Neutron installer and `make`. The storage checker and ELF tools run against real configuration data and tiny compiled fixtures. The cases include both modes, invalid input, config drift, failed or missing objects, stale or failed links, empty output, wrong architecture, relocatable output and missing or non-code symbols. No kernel build or dispatch ran.

## ARM32 dependency

Neither project tree nor the inspected tool archives supplied `qemu-arm` or `qemu-arm-static`. `out/adb-build/qemu-aarch64-static.tgz` contains only the AArch64 emulator. The saved musl `crt1.o` is ELF64 AArch64. The separate `out/tulip-android-boot.orZ2YYT0/emulator-pkg` archive contains `qemu-system-aarch64`. A private copy failed to start because the host lacks `libcapstone.so.5`, `librdmacm.so.1`, `libibverbs.so.1`, `libslirp.so.0`, `libvdeplug.so.3`, `libxdp.so.1`, `libdaxctl.so.1` and `libfdt.so.1`.

For offline ARM32 execution, stage a verified host `qemu-arm-static` and a matching ARM hard-float toolchain with static libc and Linux UAPI headers. CI v2 already requests `qemu-user`, `gcc-arm-linux-gnueabihf` and `libc6-dev-armhf-cross` for the existing `tests/test-tulip-qseecom.sh --arm` step. Actual ARM32 execution and the kernel link remain unverified.
