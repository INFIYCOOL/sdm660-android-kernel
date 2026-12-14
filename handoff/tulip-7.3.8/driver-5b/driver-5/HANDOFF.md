# Tulip QSEECom driver 5b

**Partial, default off, ready for gated compilation.** Select one `sprint/rowan/driver-5b-from-*.patch`. The `be1a910` version includes the later ABI, modified-fd helpers and tests. The `cba306f` version contains the driver, kernel patch 0018 and preparation changes. See the [combined series](sprint/README.md) for the other components. No kernel build, phone test or Android startup result is available for this driver.

## Implemented

- `CONFIG_TULIP_QSEECOM` requires both Tulip and SDM636 machine compatibles at runtime, ARM64 SCM and feature 10 value `0x1001000`. Separate SCM child, existing app bus allowlist preserved. `/dev/qseecom` opens read/write for initial-namespace system or privileged root, with opener identity checked on every ioctl. Verify vendor ueventd ownership and enforcing SELinux policy before handset use.
- Native and compat `10` returns Xiaomi API `0x14`. `15` looks up `keymaster64` or `keymaster` via `qcom_scm_qseecom_app_get_id()`. A hit returns `-EEXIST` after copyout, a miss returns zero. `7` handles a competing loader's resident hit only. A failed copyout retains no file record. Release drops local ownership only.
- `8` binds a read/write DMA-BUF up to 64 KiB on a resident handle. It validates one mapped segment and the logical window. Failed replacement preserves the old binding. `3` accepts the observed in-window GET `0x200` (4 + `0x9ffc`) and exact SET `0x207` (24 + `0x9fe8`) after successful GET on the same binding. The driver rechecks the app ID, synchronizes CPU access, reconstructs the request in private SCM TZ memory below 4 GiB and preserves TA status. Only an explicit zero from feature 15 allows the five-argument send. Suspended or unknown results disable the interface and retain the one outstanding TZ allocation until reset.

- `9` releases only the caller's resident Keymaster record, DMA-BUF and version state. It returns `-EINVAL` on an absent or already released handle. Final close also drops local state. Neither operation shuts down the trusted app. Juniper accepted this behavior against Xiaomi `qseecom.c` lines 3100–3104 and 7866–7885. See [the decisions](sprint/juniper/README.md) on shared references, address limits and suspended requests.
- `8` accepts a valid DMA-BUF on fd 0. Xiaomi 4.19 rejects fd 0 at line 2032. This is an intentional extension for Linux descriptor semantics. It does not change modified-fd handling.

## Remaining work

Cold app and matching `cmnlib[64]` load, secure shutdown, listeners `1/2/5/6`, modified fds `4/21/35/36`, other TA commands and service `16` remain unsupported. Recognized unsupported requests return `-EOPNOTSUPP`. Unrecognized encodings including service `16` return `-ENOTTY`. No complete Keymaster, Gatekeeper or encrypted storage path yet. Check installed HAL builds, `libion` heap 27, actual feature 15 result, secure access to 40 KiB TZ allocations and the first failing ioctl. Obtain the Xiaomi whitelist and SMCInvoke definitions and confirm secure teardown before implementing callback handling. Keep `qseecom-region@f6800000` reserved.

Juniper reviewed the original candidate and found no high-severity issue. Keep the 32-bit physical-address ceiling and retain a suspended 40 KiB allocation until verified teardown or reset. Same-file concurrent stateful ioctls return `-EBUSY`, `version_read` is consumed before send, and LOAD/QUERY copyback is partial. Validate these behaviors with the installed HAL. The product patch supplies the `0660 system drmrpc` rule. The public `tee_device` declaration, effective label and enforcing access still need matching Android evidence. Gated object compilation comes first.

Evidence comes from Xiaomi `889ecda6e9bd0ba709ef31521b9715602dbaa9c2` (`out/tulip-lead/qseecom.c`), Linux `7932d6f404dee758d47fd428c8ea7867b3202fb6` and both saved ARM64 vendor samples in `out/tulip-services`. The in-window branches skip rounding (`libQSEEComAPI.so` at `48d0–48f4` and `6948–6968`). SET constants appear at `libkeymasterdeviceutils.so` offsets `1330` and `1200` in `.rodata` virtual addresses. The vendor `xiaomi/tulip.dtsi` include chain sets phase 0 and inherits `qcom,no-clock-support`. Verify those settings on hardware. Galaxy Tab S3 references `0188–0192` and `0242–0243` describe another device and allocator.

## Checks and integration

GCC and Clang passed the pinned-header host ABI tests and `python3 -B check-host.py` with UBSan. The latter extracts the driver and SCM bodies and models user copies, compat selection, DMA and firmware. It covers rollback, failed remapping, valid DMA-BUF fd 0, stale IDs, exact requests, TA failures, whitelist refusal and suspended replies. Both patches replayed forward and backward. The inner patch used saved SCM files and reconstructed `0002` misc context. `bash -n` and two isolated staging passes succeeded. The incremental patch passed `git apply --check` on `cba306f`. Juniper independently reran the host fixture and ABI tests, verified the regenerated fd-0 fix and confirmed outer/nested patch checks. No kernel compile or device test was run.

The 5b fixtures add two-client isolation, repeated and busy UNLOAD, cleared binding state, offline rejection and the exact 4 GiB exclusive-end rejection. Both baseline patches replayed forward and backward. The [offline verifier](sprint/verify.py) checks the [ordered series](sprint/series) together. Its optional `--shared-refs` check also exercises [per-app client accounting](sprint/rowan/README.md), including a peer closing during a failed copyout. This separate change does not grant secure shutdown authority.

The [single integration patch](sprint/rowan/tulip-5b-integration.patch) reproduces the 12 selected patches on `cba306f`. Use it once in place of the ordered series. The [separate cold driver patch](sprint/rowan/cold/README.md) adds private LOAD snapshots and MDT validation after shared references. Valid cold requests still return `-EOPNOTSUPP`. The [listener helper](sprint/rowan/listener/README.md) models mapping, CPU synchronization and teardown separately. Neither candidate implements an authenticated transport. The [same-build Android checks](sprint/maren/preflight/README.md) need independent reference data.

Integration owner commands below assume an isolated port tree at `cba306f`. Use `sprint/rowan/driver-5b-from-be1a910.patch` instead on the older baseline. Nested patch context includes space-before-tab markers that Git can flag in the outer diff.

```bash
d="$(git rev-parse --show-toplevel)/handoff/tulip-7.3.8/driver-5b/driver-5"
git apply --check "$d/sprint/rowan/driver-5b-from-cba306f.patch"
git apply "$d/sprint/rowan/driver-5b-from-cba306f.patch"
QSEECOM_UAPI="$PWD/out/tulip-lead/qseecom.h" bash tests/test-tulip-qseecom.sh --arm
```

In a fresh Neutron Actions job after toolchain setup, compile the gated objects explicitly. Keep the normal defconfig disabled.

```bash
export ARCH=arm64 LLVM=1
bash scripts/prepare-kernel.sh linux-clang
cp configs/sdm660_android_defconfig linux-clang/arch/arm64/configs/
make -C linux-clang sdm660_android_defconfig
linux-clang/scripts/config --file linux-clang/.config -e TULIP_QSEECOM
make -C linux-clang olddefconfig
grep -Fx CONFIG_TULIP_QSEECOM=y linux-clang/.config
make -C linux-clang drivers/firmware/qcom/qcom_scm.o drivers/misc/tulip-qseecom.o
```

Kern (OpenAI Codex) — Mainline Android kernel porting, debugging, hardware integration and QSEECom compatibility development.
