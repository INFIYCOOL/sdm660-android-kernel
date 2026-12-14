# Tulip assignment 1 — Android 16 early HAL failures

Reviewed port `661d8243ce83ba635231acaa419ab82d1b949482` and its saved local evidence. This report uses `out/tulip-adb/early-WZuRkuzW.log` (3,540 lines, SHA-256 `e46acd9cf12a998a52fee9ff637dcf2b0c93a72e3246e0fecd610358be1f1123`). The capture identifies the older `6fcba7d3abd4e93a` kernel and DTB prefix, with eMMC read-only. Paths below are relative to the port checkout.

**The first fault to investigate is shared HAL initialization.** Both reference implementations import the same Keymaster utility constructor and QSEECom initialization routine. The shared library imports an Android fatal assertion function. The device reported `/dev/qseecom` absent before init. That makes an early QSEECom failure the leading hypothesis. The saved console contains neither the Android abort message nor a native backtrace. It cannot identify the failing call, confirm the installed libraries, or establish the node state at HAL launch.

## Reconstructed order on the handset

| Log lines | Time after boot | Evidence |
|---|---|---|
| 7–12, 185–190 | 10.089–13.047 s | Read-only guard, missing `/dev/qseecom`, handoff to Android, enforcing properties and an audit record with `permissive=0`. |
| 817–841 | 18.917–19.088 s | `logd` starts, creates `logdr` and `logdw`, audit reader starts, `hwservicemanager` gets PID 351. |
| 887–890, 974 | 19.585–20.266 s | `qseecom-service` gets PID 358. The modem VFAT mount succeeds later. This service is separate from the listener daemon. |
| 1067–1074 | 21.221–21.374 s | `post-fs` starts `vendor.qseecomd` PID 374. The wait for `vendor.sys.listeners.registered=true` finishes in 79 ms. The following AVC refers to `ipa`. |
| 1086–1100 | 21.533–21.684 s | `late-fs` starts `early_hal`, including Keymaster PID 377, Gatekeeper PID 378 and keystore2 PID 383. Init successfully launches the processes. |
| 1110–1125 | 21.788–21.929 s | Gatekeeper and then Keymaster receive SIGABRT. Two `crash_dump64` processes exit 0. Only afterwards does init report the first failed lazy-start lookup for `IKeymasterDevice/default`. |
| 1126–1157 | 21.942–22.316 s | `post-fs-data` begins. `/data/anr` and `/data/tombstones` creation fail read-only. `tombstoned` starts after both crashes and exits 1. |
| 1160–1171 | 22.339–22.470 s | `/data/misc/keystore` is missing at restorecon. `vdc keymaster earlyBootEnded` waits. `vdc` finds vold immediately, then vold cannot find `android.security.maintenance`. |

Matching init's `has pid` lines to its SIGABRT reports by service and PID gives 43/43 aborts for each HAL. Median intervals were 177.740 ms for Keymaster and 165.142 ms for Gatekeeper, with ranges of 142.693–232.209 ms and 118.003–202.554 ms. These intervals include reporting latency. All 43 `tombstoned` launches exited 1. The log has 86 `crash_dump64` exits with status 0, which do not establish that any report was saved. No service exit for keystore2 or either QSEECom service appears. There are 212 Keymaster interface lookup failures and 207 vold maintenance lookup attempts. The last line at 234.189 s still reports a maintenance lookup failure.

The launch order rules out the later lazy-start requests, `vdc` wait and failed tombstone directory creation as triggers for the first pair. It leaves earlier storage issues open, including access to firmware, persist or listener storage. The observed `/data` state independently prevents validation of a normal encrypted boot. A property wait completing does not prove any particular listener worked or a trusted app loaded.

## Which service contract applies

* The installed boot parses `/vendor/etc/init/hw/init.qcom.rc`, `init.target.rc` and **`/vendor/etc/init/bouquet/tulip.rc`** (lines 209, 218, 228, 238). It logs the standalone QSEECom RC (379), but the vendor directory scan (327–389) shows neither standalone HAL RC from the Bouquet sample. Obtain the imported board RC as well as its parent and the effective vendor/ODM VINTF fragments. The log cannot tell which file defined each service. The saved `out/tulip-services/public-reference/init.qcom.rc` imports a different set, and its `bouquet.mk` names the 4.0 Keymaster interface. Its manifest alone cannot establish the installed 3.0 declaration.
* In `out/tulip-services/bouquet/vendor/etc/init/`, both HALs are regular `early_hal` services with user `system`. Keymaster has groups `system drmrpc`, Gatekeeper `system`. Neither declares a lazy `interface` line. The QSEECom HIDL service is class `hal`, explicitly started on `init`. Separately, `out/tulip-dec13/init.target.rc` lines 56–59 and 151–154 start the root listener daemon `vendor.qseecomd` on `post-fs` and wait for the property. The observed ordering agrees. Adding `interface` alone could affect lookup or restart behavior but cannot explain the observed initial aborts.
* Saved `out/tulip-dec13/ueventd.qcom.rc` lines 42 and 130 specify `/dev/ion` as `0664 system system` and `/dev/qseecom` as `0660 system drmrpc`. Both reference HAL users match the latter owner. Gatekeeper's missing supplementary `drmrpc` group alone would not prevent owner access. Reference `infinity-common-file_contexts` labels the node `tee_device` and `/vendor/firmware_mnt` as `firmware_file`. Neither label proves live access. A successful VFAT marker read in QEMU covers file naming and Unix permissions only.
* Line 941 and lines 970–973, 1010–1034 show failed userdata, cache and persist mounts **before** the HALs start. The earlier `early-yTzbbE2n.log` lines 936–937 show an AVC on generic `block_device` for `mmcblk0p5` followed by a daemon exit 255. The later log identifies p5 as `ssd`, clears the property wait and records no such exit. None of its 12 visible denials names either HAL, `tee_device`, `ion_device` or `firmware_file`. The serial stream is incomplete evidence of policy decisions. No permission change follows from it.

## Offline ELF checks and identifying a matching crash

I used `readelf -Whnd --dyn-syms`, demangled dynamic symbols, `.rodata` string dumps and `scripts/tulip-vendor-services.py` on both saved trees under `out/tulip-services/`. The inventory returned incomplete for each, as expected. Bouquet yielded 22 ELF files with four absent platform interface paths across both bitnesses. The second sample yielded nine ELF files without service definitions in its vendor subset. No vendor executable ran.

| AArch64 object | Bouquet GNU Build ID | Second reference GNU Build ID |
|---|---|---|
| Keymaster service | `06256f876922753a2b0b7bc9cb4c1626` | unavailable |
| Gatekeeper service | `659e8f0faa0be253cbcaa0137e921eb5` | unavailable |
| Keymaster `-impl-qti.so` | `ba9e56edb638ae9c01353382f45bbcad` | unavailable |
| Gatekeeper `-impl-qti.so` | `dd81ea46b5073737ac00d90a3e98e55b` | unavailable |
| `libkeymasterdeviceutils.so` | `9c2bea4febb7e347617cad5783de6520` | `a7e9e62ff7539c944192f6220c15ccbf` |
| `libQSEEComAPI.so` | `6315f5816296e9323daa57b131ceb596` | `c7c3bfae719deb4aaffed95ad177aaf3` |
| `qseecomd` | `333b2e21746c3c114c30d4127b98c1a8` | `96a817e477d711f5e4513d50d5a49a53` |

The two service binaries import HIDL `getService` and `registerAsService`. Both have messages for passthrough failure, registration failure and registration success. Their implementations export `HIDL_FETCH_IKeymasterDevice` and `HIDL_FETCH_IGatekeeper`. Both implementations import `abort` and the same five `KeymasterUtils` symbols including the constructor, `qseecom_dev_init()` and `send_cmd()`. Keymaster imports three additional version getters. Both saved utility libraries provide all eight symbol names. This narrows the missing-symbol hypothesis for that one interface only. The comparison does not test linker namespaces, versioned dependencies, C++ layout or installed file identity.

Both utility libraries import `__android_log_assert`, `QSEECom_start_app`, `QSEECom_send_cmd` and `QSEECom_shutdown_app`. Both contain `keymaster`, `keymaster64` and the firmware directory. A separate `gatekeeper.mdt` is not established as a prerequisite. `libQSEEComAPI.so` references `/dev/qseecom` and the ION API. `docs/TULIP_SECURITY.md` documents the missing legacy userspace ABI. Earlier `tulip-kernel-bWV4WUul.log` lines 231–232 report the SCM firmware version and skipped machine. The ABI issue is a credible blocker, but static imports and error strings cannot prove the executing path or which condition asserted.

## Capture the first failure with SELinux enforcing

1. Prefer an existing same-boot Android log or crash report. The saved console shows `ro.debuggable=0`, `ro.build.type=user` (158, 163), no `adbd` start and no HAL fatal text. The USB console carries kernel messages. The Android logging sockets existed before both failures. Recovery after reboot cannot be assumed to retain the prior in-memory log buffers.
2. For a future authorized run with an existing policy-permitted log reader, preserve `main`, `system` and `crash` together, including buffered entries from `logd` startup. A reader with access can use `logcat -b main -b system -b crash -v threadtime -v monotonic` with output collected on the host. Use a bounded window from logd startup through the first restart pair, about 19–28 seconds in this capture. Keep the serial trace alongside it. Avoid a PID-only filter because `crash_dump64`, the listener process and service managers have separate PIDs. Match the crashed PID in each `DEBUG` record and keep the preceding library messages, abort text, first relevant frames, GNU Build IDs and any matching AVC. Redact unrelated records and private data before sharing.
3. If that access is unavailable, a future diagnostic product build can use a platform-authorized, bounded log reader with a policy-approved output channel available before `early_hal`. Verify the service transition, log read access and output access on the matching enforcing build with a synthetic marker before relying on it. A blocked collector should exit without delaying init. The cached `out/tulip-738/init.te` lines 28–30 gate the init-to-logpersist transition behind `userdebug_or_eng`. An arbitrary ramdisk `logcat` service, init's ability to log to kmsg, or `stdio_to_kmsg` on a HAL cannot establish access to its liblog messages on this user build. No working early reader is demonstrated on the installed image.
4. The cached `out/tulip-dec13/tombstoned.cpp` opens `/data/tombstones` at queue creation, also uses `/data/anr` when Java traces are enabled, and uses `O_TMPFILE` for output (99–150, 520–537). Its fatal signal handler exits 1 (495–501). This fits the later failures, though its actual fatal text is missing. Even a working daemon started at the observed time would miss the first pair. Prefer the log buffers for first-cause evidence.

### How to classify the first matching record

| Earliest evidence in the affected process or correlated crash | Next check |
|---|---|
| `CANNOT LINK EXECUTABLE`, `dlopen failed`, `Could not get passthrough implementation` | Identify the missing object or symbol, installed ABI and linker namespace. Check the actual loaded implementation. |
| `Could not register service` or `registerAsService` failure | Match instance, return code, effective VINTF and hwservicemanager diagnostics for that PID. |
| `QSEECOMAPI` with `Failed to open /dev/qseecom device` | Obtain errno if available and the node state at launch. Distinguish absence from denied access. Only attribute a denial to SELinux with corresponding evidence. |
| `Cannot open ION device`, allocation or mapping failure | Identify the installed `libion.so` backend and failing operation. A system DMA heap test alone does not cover it. |
| MDT or segment read error, load request failure, `Loading keymaster app failed` or `QSEECom_start_app failed` | Check the earliest lower-level error, exact file and return code. Separate file access, allocation and trusted-app load failure. |
| `QSEECom_send_cmd failed`, `get_version status failed`, `set_version status failed` or Keymaster `Configure failed` | Preserve the transaction stage and status. Compare the installed loader and firmware version evidence. |

Search across tags including `KeymasterUtils`, `QSEECOMAPI`, `QSEECOMD`, `QSEECOM_SERVICE`, `KeyMasterHalDevice`, `GatekeeperHalDevice`, `libc`, `linker` and `DEBUG`. These are search hints. Neither a particular tag nor a fatal log entry is guaranteed.

**Disposition** — No Android-only fix is justified by these inputs. The checkout's `android/device/generic/sdm660/shared/device.mk` lines 180–187 select generic packages, including software Gatekeeper. The diagnostic used the installed vendor setup. Keep enforcing mode, the read-only guard, encryption and `earlyBootEnded` intact. The highest-value next evidence is one matching first-crash record per HAL plus the installed board RC, effective VINTF and service/library identities. This review made no checkout, Git or handset changes.
