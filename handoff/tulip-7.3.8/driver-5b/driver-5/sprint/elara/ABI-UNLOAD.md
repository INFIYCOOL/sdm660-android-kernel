# UNLOAD_APP userspace gate

Apply `elara/abi-unload-after-12.patch` after the first 12 entries of `sprint/series`, ending with `lyra/first-crash-evidence.patch` on `cba306f1193095b33c2e7ecd556689bfc54c9bc1`. The patch touches three files under `tests/`. CI v2 and full-link already run `bash tests/test-tulip-qseecom.sh --arm` before kernel preparation in both link modes. The existing bughunt workflow also calls that test. Ordinary kernel build inputs and workflows are unchanged.

`sprint/verify.py` still sees **30** comparison lines (15 `SAME`, 15 `FIELD`) before `test_modfd`. The existing pinned UNLOAD_APP equality is supplemented by three `_Static_assert` checks for magic and number 9, no direction or payload, and distinction from external ELF unload. The decoder must return `-ENOTTY` without changing output even with no payload.

The shell test extracts driver-5b's file state, `tulip_ioctl`, `tulip_dispatch`, `tulip_keymaster` and `tulip_drop_client` into a private header. The userspace model checks both Keymaster names, per-file cleanup, one buffer release, version reset, peer isolation, duplicate unload, absent or zero ID, unsupported name, wrong ioctl encoding, denied access, offline and busy states. Unexpected copy, lookup, bind or send calls abort. Kernel locking, authorization and resource operations are stand-ins. The test makes no firmware calls. Review the fixture when switching driver variants or changing those definitions. Direct builds of the C source without `TULIP_TEST_DISPATCH` retain the standalone ABI checks. Use the shell test to include dispatch.

## Expected evidence

The pinned `qseecom.h` must pass SHA-256 `203c76d43129154049e207bd5a81d0871460a7b67ec1e64a3b31fc44ffc27f91`. A fresh `out/tulip-abi.XXXXXXXX/` holds that header, `tulip-dispatch.h`, native `host`, static `arm` and `arm64`, and stdout captures `arm.log` and `arm64.log`. The trap removes this directory on exit. No ABI artifact is uploaded. The workflow log retains the tool paths, digest check and test output.

| Binary | Compiler | Runtime |
| --- | --- | --- |
| `host` | `${CC:-cc}` | native |
| `arm` | `arm-linux-gnueabihf-gcc -static` | `qemu-arm` |
| `arm64` | `aarch64-linux-gnu-gcc -static` | `qemu-aarch64` |

Each emulator must exit zero and print both of its exact lines below in its own capture. A native 64-bit success cannot substitute for the ARM64 result.

```text
PASS Xiaomi 4.19 32-bit UNLOAD_APP local client release
PASS Xiaomi 4.19 QSEECom 32-bit layout and bounded shared buffers
PASS Xiaomi 4.19 64-bit UNLOAD_APP local client release
PASS Xiaomi 4.19 QSEECom 64-bit layout and bounded shared buffers
```

## Offline reproduction

Run from `driver-5/sprint/elara/` with Python, PyYAML, Git, Bash, GCC, Clang and Linux UAPI headers. The checker uses the saved port checkout and `out/tulip-lead/qseecom.h`. The second command also needs LLD, `out/adb-build/sysroot` and the hash-checked `out/adb-build/qemu-aarch64-static`.

```sh
python3 -I -B check-abi-unload.py
python3 -I -B check-abi-unload.py --arm64
```

The extended run passed strict 12 + 1 replay and restoration, YAML and Bash checks, `verify.py`'s Clang ARMv7 and AArch64 layouts, and 16 offline command cases. Two use native GCC or Clang with simulated cross commands. Fourteen cover absent tools, bad UAPI digest, each compiler or emulator failing, and each width missing a binary, reporting the wrong width or omitting either required line. Emulator failure is tested even after both markers appear. The additional ARM64 run compiled the patched suite with Clang and musl and executed it under saved QEMU. ARM32 execution and the CI GCC cross builds remain unverified locally. Only the ABI step ran. No kernel build, CI dispatch or handset test ran.
