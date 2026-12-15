# Tulip ARM32 userspace verification

The current integration suite passed under `qemu-arm` on `c5e33b5e5dad5881faf30657b964bcff41a69a25`. Both a fresh download and a local package replay produced the same static ARM ELF32 EABI5 hard-float executable. Its SHA-256 was `3e4dabac15772e6a339d3873dbdad48575eb989b029df34a164410a944560ed8` with Clang and LLD 23.1.5. Different host tool versions can change that digest.

## Run

Use x86-64 Linux with Python 3, Git, curl, bsdtar, Clang with ARM target support and LLD in `/usr/bin` or `/bin`. Run from this directory with a local port repository. `--ref` defaults to its `HEAD`. The saved Xiaomi UAPI defaults to `PORT/out/tulip-lead/qseecom.h`. On another machine pass `--uapi /path/to/qseecom.h` for the same file from Xiaomi revision `889ecda6e9bd0ba709ef31521b9715602dbaa9c2`, SHA-256 `203c76d43129154049e207bd5a81d0871460a7b67ec1e64a3b31fc44ffc27f91`.

```sh
python3 -I -B run-arm32.py /path/to/port --ref tulip-driver-5b
```

To replay the tested revision offline, put the four APK files below in one directory and run

```sh
python3 -I -B run-arm32.py /path/to/port --ref c5e33b5e5dad5881faf30657b964bcff41a69a25 --packages /path/to/apks --uapi /path/to/qseecom.h
```

The default download uses `https://dl-cdn.alpinelinux.org/alpine/v3.22/` with these relative paths. Each SHA-256 pin in the script was checked against the corresponding package after verifying the Alpine index signatures, package control checksums and payload hashes. The runner checks the fixed SHA-256 values before extraction. An offline run never falls back to a download.

```text
main/armv7/musl-dev-1.2.5-r13.apk
main/armv7/linux-headers-6.14.2-r0.apk
main/armv7/compiler-rt-20.1.8-r0.apk
community/x86_64/qemu-arm-10.0.0-r1.apk
```

The runner reads committed files from the local Git object store. It extracts the same driver definitions as `tests/test-tulip-qseecom.sh`, including the shared client helpers when present, and enables `TULIP_TEST_DISPATCH`. All compilation and extraction take place in a temporary directory beside the script. It runs only the ARMv7 userspace executable under QEMU 10.0.0 with a Cortex-A15 CPU model. No system installation or binfmt registration is required. The five required output lines were

```text
PASS Xiaomi 32-bit modified-fd command and reply layouts and offsets
PASS QSEECom single-span bounds for 32-bit and 64-bit transport addresses
PASS Xiaomi 4.19 32-bit APP_LOADED_QUERY return and copyout rules
PASS Xiaomi 4.19 32-bit UNLOAD_APP local client release
PASS Xiaomi 4.19 QSEECom 32-bit layout and bounded shared buffers
```

Separate negative checks rejected a bad UAPI digest, a changed package, ELF64, the wrong machine, soft-float flags and an interpreter header. The release test uses the driver's actual dispatch and cleanup logic with modeled kernel services. ARM32 userspace execution is verified. The CI GCC toolchain, kernel compatibility path, DMA hardware and secure firmware remain outside this test.
