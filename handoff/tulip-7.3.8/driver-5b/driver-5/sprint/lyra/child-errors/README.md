# Tulip first-launch child error markers

**Host prototype ready. Device integration remains unverified.** The opt-in
helper in `child-errors.h` carries one terminal assertion code from each HAL's
first launch to the init process that launched it. Only init emits the two
fixed labels. The helper opens no log buffer, device node or output file.

## Why the change belongs in the child

The saved port launcher in `tests/tulip-early-log/init.c` lines 65–69 and
232–278 sets up the serial console, checks storage on the Qualcomm diagnostic
path and execs Android init as PID 1. No launcher remains to observe child
errors. The reference `out/audit-1212/core-init.cpp` lines 973–977 and 1042–1045
selects kernel logging and registers child reaping. `out/tulip-dec13/init.rc`
lines 436–437, 617–624 and 645–675 start logd before `early_hal` and tombstoned
after it. Those references establish neither a usable Android log reader nor
forwarding of child assertions to serial.

The reference review `review/opencode-security/allocator.md` lines 49–61
identifies a common `KeymasterUtils` constructor in `libkeymasterdeviceutils.so`.
Both HALs can hit its assertions. The two reviewed ARM64 builds differ. Their
assertion sites are candidates until the installed build is matched.

## Host verification

Copy this folder intact to a Linux host with Python 3 and a C++17 compiler.
Run from this directory. The runner creates and removes its own temporary
directory here. It compiles only the synthetic host fixture.

```sh
python3 -I -B test.py
CXX=clang++ python3 -I -B test.py
```

GCC and Clang passed with the feature off and on. The fixture passes a real
nonblocking eventfd across fork and exec. A synthetic wait status models
SIGABRT after a normal fixture exit. Checks cover all six labels, fallback
success, overlapping HALs, wrong PID, normal exit status 6, SIGTERM, duplicate
writes, an invalid counter, saturation, silence, failed launch and retries.
The child preserves `errno` and reaches the original failure sentinel even
when reporting fails. The fixture neither crashes a process nor runs vendor code.

## Matching diagnostic build

Use a matched Android platform and vendor build with the actual second-stage
init service start and reap sources, both selected service executables and
the matching utility source for each active ABI. Verify effective service
names, library build IDs and code paths first. The saved Bouquet RC files
name `keymaster-3-0` and `gatekeeper-1-0` as `early_hal` services. A ramdisk
change alone cannot add these calls to the installed executables or library.

1. Enable `TULIP_CHILD_ERRORS=1` consistently in the diagnostic targets only.
   Keep one `FirstLaunch` object per selected service in init for the whole
   boot. `Prepare()` before its first fork returns a private nonblocking
   eventfd. In the parent call `Bind()` with the fork result. Setup or fork
   failure consumes the attempt. Never bind a retry to the previous channel.
2. In the selected fork child only, preserve this descriptor through the
   launcher's fd cleanup and call `PassToExec()` immediately before the service
   exec. Keep all unrelated descriptors close-on-exec. Agree on a private,
   collision-free descriptor handoff in that build. The fixture uses an argv
   number solely to exercise exec. Never accept an arbitrary fd from an
   external input. `Adopt()` checks flags and assumes a trusted eventfd.
3. At service entry, call `Adopt()` before loading the implementation or
   constructing the utility. It restores close-on-exec. Pass that descriptor
   directly to the instrumented startup path, keep it private and close it on
   successful initialization. Do not expose it to other services or descendants.
   If handoff fails, disable reporting and continue the original launch.
4. Insert the corresponding `Report()` immediately before each **existing**
   terminal assertion. Leave the original assertion, fallback, cleanup and
   error handling in place. Never report a recoverable first load failure.

```cpp
// Inside the existing failure branch after both app names failed.
tulip::Report(diagnostic_fd, tulip::Site::BothLoadsFailed);
// The original fatal assertion follows unchanged.
```

| Terminal branch | Site |
|---|---|
| Both application loads failed | `BothLoadsFailed` |
| Shared buffer was null | `NullSharedBuffer` |
| Get-version command failed | `GetVersionCommand` |
| Get-version result failed | `GetVersionStatus` |
| Set-version command failed | `SetVersionCommand` |
| Set-version result failed | `SetVersionStatus` |

5. In init's existing reap path, pass the matching original `siginfo_t` to
   `Finish()` before service restart. Preserve normal reaping and exit handling.
   A matching signal death by SIGABRT permits one nonblocking read. Only a
   known code yields a marker. Two valid reports add outside the allowed range.
   Emit at most the following fixed fields through init's existing kernel logger.

```cpp
const auto marker = first_launch.Finish(child_info);
if (marker.site) {
    LOG(INFO) << "tulip_child_error hal=" << marker.hal << " site=" << marker.site;
}
```

The marker describes the first launch and is emitted at reap time. It cannot
supply an Android error timestamp, prove the underlying failure or fill the
two-feed classifier's child record. A linker failure before the hook, an
uncovered assertion or a lost report leaves the site unknown. A process with
the fd can supply a code, so the observation depends on the trusted build.

## Deployment gate

`out/audit-1212/domain.te` line 33 permits `init:fd use` in the reference
policy. That alone cannot establish eventfd access through the actual domain
transition. `out/tulip-738/init.te` lines 125–127 cover init's kmsg writes.
Verify descriptor retention, existing enforcing policy, selected ABI and
fixed marker delivery with a controlled diagnostic build. If any check fails,
keep the feature disabled. No new SELinux grants, log readers, stdout or stderr
redirection, or raw log storage are required by the design. Preserve read-only
eMMC, encryption, enforcing SELinux and normal service failure behavior.
