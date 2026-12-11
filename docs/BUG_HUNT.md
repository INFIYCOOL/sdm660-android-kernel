# Bug hunt (2026-12-03): static review so far, and the harness that finds the rest

Principle: a bug found on a desk costs one patch; a bug found on the phone costs a test cycle. Nothing below was compiled or run on hardware.

## Found by review (fixes in fixes/0006-bughunt-fixes-on-series.patch)
| # | Where | Problem | Severity | Fix |
|---|---|---|---|---|
| 1 | android/.../shared/bin/start_remoteprocs.sh | shebang was `#!/vendor/bin/sh`; the vendor shell is optional, so init's `exec` can fail with ENOENT and the modem/ADSP never start, silently. The repo's own set_wlan_mac.sh uses `/system/bin/sh` | high for Android bring-up | `#!/system/bin/sh` |
| 2 | tulip/BoardConfig.mk (series patch 3) | removes `androidboot.selinux=permissive`. The sepolicy is still the SDM845 one plus three genfscon lines, so enforcing blocks services and makes first boots hard to debug | high for Android bring-up | permissive stays default; `TULIP_SELINUX_ENFORCING=true` opts in |
| 3 | liblight/lights.c (series patch 3) | the new scaling `value*max/255` can round a non-zero request to 0 and switch the panel off (the old code forbade 0) | medium | clamp non-zero requests to at least 1 |

## Concerns I could not settle by reading (need a runtime test or the device)
- xt_quota2 (series patch 1) now respects inversion in grow mode and skips the logging transition when `--no-change` is set. Both differ from the Android common kernel. Android's netd rules should not use them, but this is unverified.
- uid_sys_stats (series patch 1) removed the deferred-work path: the exit probe now takes the bucket spinlock unconditionally and a new `snapshot_lock` mutex serialises proc readers/writers. The reasoning in the patch holds on reading, but lock ordering across update_io_stats_all/update_io_stats_uid cannot be proven without lockdep. This is what the QEMU harness is for.
- genfscon paths in tulip/sepolicy/genfs_contexts are guesses: the rmtfs path ends in `/rmtfs`, but the mainline driver names its child device `qcom_rmtfs_mem<N>`. Check `ls /sys/devices/platform/85e00000.memory` on the phone.
- The first-stage `exec - root -- /system/bin/modprobe` under enforcing SELinux is untested.
- reserved-memory: every region the stock DTB reserves for firmware is also reserved in the mainline tulip DTB, except the last 26.6 MiB of the stock "splash" region (0x9dd64b00-0x9f7ff000). Mainline reserves only the 9.8 MB framebuffer. Harmless unless the display scans out beyond it.

## Checked and fine
- All 29 PRODUCT_COPY_FILES sources and all 29 Android.bp srcs in the Android tree exist.
- The committed dtbs/sdm636-xiaomi-tulip.dtb differs from the previous commit only by the ramoops layout (patch 0005) and equals the v10-testing DTB.
- The series applies cleanly in order on 7626956, and 0006 applies on top of it.
- Codex's 7626956-era uid_sys_stats fix (GFP_ATOMIC) was correct; the later series removes that code path entirely.

## The harness (find the rest before hardware)
- `configs/debug-qemu.fragment`: lockdep (PROVE_LOCKING), DEBUG_ATOMIC_SLEEP, KASAN, UBSAN, spinlock/mutex/list debugging, panic on oops.
- `tests/qemu/init.c`: static aarch64 init that exercises memfd+seals, the fsync counter, /proc/uid_* files and the exit probe under concurrent forks from several uids.
- `tests/qemu/run-qemu.sh`: boots in QEMU "virt" and fails on any BUG/WARNING/lockdep/KASAN/UBSAN/sleep-in-atomic/use-after-free line, or if the init does not print `ANDROID-FEATURES: OK`.
- `.github/workflows/bughunt-qemu.yml`: builds the debug kernel with gcc, builds the init, runs it. Manual trigger.
The original GFP_KERNEL-in-atomic bug would have printed "BUG: sleeping function called from invalid context" here.

## More tools for the compile agent (cheap, no hardware)
1. `make W=1` on net/netfilter/xt_quota2.o drivers/misc/uid_sys_stats.o fs/sync.o, with GCC and with Neutron Clang. Report every warning.
2. `make C=2` (sparse) on the same files, and `scripts/checkpatch.pl --strict` on patches/[0-9][0-9][0-9][0-9]-*.patch.
3. `make coccicheck MODE=report` on the same directories.
4. Run the QEMU workflow with the clang-built kernel as well (KASAN needs the same compiler support).
5. xt_quota2 behaviour (decrement, grow, invert, no-change, alert log) needs iptables in a root filesystem; add it as a second QEMU stage later.

## Not covered
Anything specific to the SDM636 hardware (display, touch, USB gadget, modem, audio, regulators). Only the phone finds those; the log routes in docs/GETTING_THE_LOG.md are for that.
