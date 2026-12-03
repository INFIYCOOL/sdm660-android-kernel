> **AI disclosure:** this document was prepared by an AI agent (OpenHands) on behalf of INFIYOP.

# v12-testing — pre-release: a bug hunt that runs on a desk, and three fixes it justified

**Status: testing build. Not a release candidate. Nothing has been booted on a phone.**

v11 was about getting a log off the phone. v12 is about not needing the phone for the bugs a
desk can find: a QEMU harness that boots a KASAN + lockdep build of this kernel and exercises
the Android-only code paths, plus the three defects static review of the incoming series
turned up. The kernel also moved to an explicit pinned source, so a build can no longer
silently pick up a different tree.

## What changed

1. **Merged the five-commit series** (`c5b9706..eef3268`, the branch behind the v12 review):
   - `uid_sys_stats` (patch 0002) rewritten again: a `snapshot_lock` mutex serialises the
     proc readers and writers, the deferred-work path is gone, the exit probe takes the
     bucket spinlock directly. `xt_quota2` now honours inversion and `--no-change`.
   - **QRTR and QRTR_SMD are built in** (`=y`, were modules), so the early transport exists
     before modules are loadable.
   - **Kernel source is pinned** to `5690ded6161e97967f9a5c23cc22a93e022c3c62` and patches are
     applied idempotently by `scripts/prepare-kernel.sh`.
   - CI now verifies the **packed** Tulip image: kernel area identical to `Image.gz`, appended
     DTB identical to `dtbs/sdm636-xiaomi-tulip.dtb`, ramdisk `/init` a static AArch64 ELF
     with no interpreter, and exact `msm-id`/`board-id` cells.
   - Android bring-up: real backlight limits, Tulip platform labels, Tulip codec routes,
     opt-in `fstab.logical`, genfscon entries, transactional firmware staging with
     size-checked backup copies.
2. **`fixes/0006` — three defects found by reading the series:**
   - `start_remoteprocs.sh` had `#!/vendor/bin/sh`; the vendor shell is optional, so init's
     `exec` could fail with ENOENT and the modem/ADSP would silently never start.
   - The series dropped `androidboot.selinux=permissive` while the sepolicy is still the
     SDM845 one plus three lines; enforcing would block services on first boot. Permissive is
     the default again, `TULIP_SELINUX_ENFORCING=true` opts in.
   - `liblight` scaling `value*max/255` could round a non-zero request to 0 and switch the
     panel off; non-zero requests now clamp to at least 1.
3. **The harness**: `configs/debug-qemu.fragment` (lockdep, `DEBUG_ATOMIC_SLEEP`, KASAN,
   UBSAN, list/spinlock/mutex debugging, panic on oops), `tests/qemu/init.c` (memfd seals,
   the fsync counter, `/proc/uid_*`, `remove_uid_range`, 25 s of concurrent exits from
   several uids with concurrent proc readers), `tests/qemu/run-qemu.sh` and the manual
   `bughunt-qemu` workflow.

## QEMU bug hunt result

Run [47083880097](https://github.com/INFIYOP/sdm660-android-kernel/actions/runs/47083880097),
GCC 13.3, `-M virt -cpu max -smp 2 -m 2G`, kernel 7.2.3 with the debug fragment:

```
13 PASS, 0 FAIL
ANDROID-FEATURES: OK (0 failures)
[   84.374876] reboot: Power down
```

No `BUG:`, `WARNING:`, lockdep cycle, KASAN report, UBSAN report, sleep-in-atomic or
use-after-free line in the 312-line console (`docs/qemu-console-v12.log`). The fsync counter
rose by exactly 20 for 20 fsyncs; memfd sealing including `F_SEAL_FUTURE_WRITE` works; the
25 s exit-probe stress under five threads did not trip lockdep.

Two **harness** bugs surfaced first, both fixed in this release:

| Run | Symptom | Cause | Fix |
|---|---|---|---|
| 47074485841 | 0-byte console log, judged as failure | the sdm660 defconfig has no PL011 driver, so the QEMU guest booted blind | `SERIAL_AMBA_PL011(_CONSOLE)` in the fragment, `earlycon`, fail loudly on an empty log |
| 47078679958 | kernel clean, judged as failure | `kmemleak: ... initialized` matched the `kmemleak` pattern | match `unreferenced object` / `BUG: memory leak` instead |

The first one matters beyond QEMU: it is the same class of mistake as v10's GCC workflow
packing an x86-64 init — the harness said "pass" or "fail" about something it could not see.

| | |
|---|---|
| Tag | `v12-testing` |
| Kernel | Linux **7.2.3**, pinned to `5690ded61` (`qcom-sdm660-7.2.y`) |
| Compiler | Neutron Clang `06092026` (24.0.0git) for the phone; GCC 13.3 for the QEMU hunt |
| Booted on hardware? | **No.** |

## Phone build

| | v11-testing | v12-testing |
|---|---:|---:|
| `Image.gz` (local) | 13,240,312 | 13,253,791 |
| Warnings / errors | 0 / 0 | **0 / 0** |
| Modules | 688 | 688 |
| `modules.tar` | 147,896,320 | 147,435,520 |
| DTBs (tulip / whyred) | 58,733 / 56,933 | **identical** |
| `boot-tulip-test.img` | 13,639,680 | 13,656,064 |
| `boot-whyred-test.img` | 13,639,680 | 13,651,968 |

`modules.tar` shrank because QRTR and QRTR_SMD are built into `Image` now. The DTBs are
byte-identical to v10 and v11; v12 changes C code, config and scripts, not device trees.

```
boot-tulip-test.img   PASS  kernel area == Image.gz (13,253,791 B), appended DTB == dtbs/…tulip.dtb
                            init: static AArch64 ELF, no interpreter, executable
                            qcom,msm-id = <0x159 0x0>, qcom,board-id = <0x40008 0x0> (exact)
boot-whyred-test.img  PASS  msm-id <0x159 0x0>, board-id <0x30008 0x0 0x10008 0x0>
```

CI: clang [47074478362](https://github.com/INFIYOP/sdm660-android-kernel/actions/runs/47074478362)
and GCC [47074472339](https://github.com/INFIYOP/sdm660-android-kernel/actions/runs/47074472339)
both passed on the series merge; both now run the packed-image verification.

## Assets

| Asset | Bytes | SHA-256 (first 16) |
|---|---:|---|
| `Image.gz` | 13,253,791 | `d61e196222b8f5d1` |
| `Image.gz-dtb-tulip` | 13,312,524 | `fc36a259095048cb` |
| `sdm636-xiaomi-tulip.dtb` | 58,733 | `f9e2fe80655523ac` |
| `sdm636-xiaomi-whyred-tianma.dtb` | 56,933 | `2244afca6379141e` |
| `sdm636-xiaomi-whyred-shenchao.dtb` | 56,933 | `7939123194d0fa15` |
| `modules.tar` | 147,435,520 | `b0911c0f1eee07f6` |
| `sdm660_android_defconfig.built` | 229,314 | `6c9bb1ad5a71166f` |
| `toolchain-config.txt` | 105 | `f663c59e5f8d58b7` |
| `boot-tulip-test.img` | 13,656,064 | `8232ee6883ec6b35` |
| `boot-whyred-test.img` | 13,651,968 | `4b1f271fc7541040` |
| `qemu-console-v12.log` | 19,830 | `4716be25b99840ae` |
| `SHA256SUMS` | — | full digests |

## How to test

```bash
fastboot boot boot-tulip-test.img     # writes nothing to the phone
```

Same three log routes as v11 (`docs/GETTING_THE_LOG.md`): USB serial, SD card,
photographable screen summary. Nothing about the phone-side behaviour changed.

## Known issues

- Nothing booted on hardware; `FEATURE_MATRIX.md` is still all `untested`.
- The QEMU harness proves the kernel code paths, not the hardware: no display, touch, USB
  gadget, modem, audio or regulators are exercised.
- QEMU "virt" logs one harmless line, `gpio-keys: deferred probe pending` (there is no GPIO
  controller in the model).
- The xt_quota2 semantics still differ from the Android common kernel (inversion in grow
  mode, no logging transition on `--no-change`); netd rules are not expected to use them,
  but that needs a root filesystem with iptables to confirm.
- genfscon paths remain guesses: check `ls /sys/devices/platform/85e00000.memory` on the
  phone to see whether the rmtfs child is `qcom_rmtfs_mem<N>`.
- ThinLTO not attempted (`CONFIG_LTO_NONE=y`).
