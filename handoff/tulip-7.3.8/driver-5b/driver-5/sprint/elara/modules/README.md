# Tulip full-link module check

The branch copy at `8b09088d14424e126293c234ccd1c2e5a00fbf31` already has the entry point in `tests/check-gated-modules.sh`. It matched the tested Bash file byte for byte, SHA-256 `b58386ee758f977c112534d24f225597ed6e2ff8f62eee8a9bdc4b8d314c2db3`.

## CI call

Inside the existing `full_link` shell block in `.github/workflows/check-tulip-qseecom.yml`, run the command below from `linux-clang` after `test -s vmlinux` and before the final configuration, ELF, symbol and digest checks. The existing call occupies that position. Invoke it once.

```bash
bash ../tests/check-gated-modules.sh
```

The job already supplies `FULL_LINK=true`, `ARCH=arm64`, `LLVM=1`, the Neutron tools on `PATH`, `RUNNER_TEMP`, `kmod`, `zstd` and Python 3.11 or newer. The script uses the prepared tree directly. It runs `make -j"$(nproc)" Image.gz modules` and `modules_install` with a private install prefix. It checks `.config` and `kernelrelease` for drift. Keeping the workflow's final ELF checks after this call covers a possible relink. The script leaves the build outputs in the job's tree and removes the temporary install, tarball, image copy and staging trees on exit.

## What the check establishes

* The SHA-256 pins preserve the original 92 `modules.all` entries and 17 `modules.early` entries, including order. Both lists are unchanged from `cba306f`. Review both pins if the Android product selection changes. Other built modules may exist outside the Android selection.
* The generated configuration must pass `scripts/check-tulip-storage.sh` and the full-link, module and Android built-in checks, including SELinux, DM crypt, verity and FEC, legacy cpusets, userfaultfd, QRTR and QRTR SMD. The script never runs defconfig or changes a config option.
* The build follows `scripts/build-kernel-clang.sh` for installation and indexing. `scripts/check-tulip-modules.py` validates the original init command, dependency closure and early ordering. `scripts/stage-tulip-early-modules.py` checks image and archive hashes and stages early and full Android selections separately. The latter uses `--qemu-vendor` for dependency ordering. It runs no guest.
* Each selected file must be an ARM64 relocatable ELF, have the signature trailer required by `scripts/package-tulip-prebuilt.py`, and report the full expected `kernelrelease SMP preempt mod_unload modversions aarch64` string also present in the decompressed kernel image. The release comes from Kbuild. The remaining flags reflect this project's configuration. `modprobe --show-modversions` must report `module_layout` and every reported CRC must agree with the same build's `Module.symvers`. Early payloads must match vendor bytes. Both original early `--show-depends` probes run against the private tree.

Expect hashes for `Image.gz`, `modules.tar`, `.config` and `Module.symvers`, counts for 92 vendor and 17 early modules, the checked symbol count, full vermagic, and a final `PASS Tulip gated module compatibility` line. Signature trailer presence alone cannot establish signer trust. The checks cover offline compatibility with newly built modules. Runtime loading, SELinux enforcement, encrypted startup and compatibility with pre-existing installed binaries require separate evidence.

## Offline reproduction

From this directory, pass a branch checkout with the tracked `out-73/sdm660_android_defconfig.built` reference, Android device files and project scripts.

```bash
python3 -I -B test-gated-modules.py /path/to/port
```

All 19 cases passed. The fixture substitutes `make` on a restricted path, assembles data-only AArch64 ELF metadata with Clang and uses actual kmod, Zstandard, tar and project scripts. It supplies the later required configuration options in a private copy of the older config. The positive case checked 184 synthetic symbol versions. Negative cases include build and installation errors, wrong invocation, stale image, absent built-ins, encryption and SELinux regressions, changed lists or init, config drift, missing metadata or module, wrong image, release and flag mismatches, incorrect CRC and absent signature trailer. No kernel compilation or module insertion ran.
