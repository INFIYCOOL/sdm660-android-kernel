# Tulip early Android security services

## Evidence from the phone

The [28632a1 diagnostic](../handoff/tulip-7.3.8/28632a1/README.md) kept eMMC read-only. In the 234-second capture the modem VFAT partition mounted at `/vendor/firmware_mnt` at 20.266 seconds. The Bluetooth and DSP firmware mounts also succeeded. Android started `vendor.qseecomd` at 21.228 seconds and the listener property wait completed. The first `gatekeeper-1-0` and `keymaster-3-0` aborts occurred at 21.788 and 21.811 seconds. Each service aborted 43 times. The log ends without a HAL abort message or Zygote start. `vdc keymaster earlyBootEnded` was still waiting. A successful mount or property change cannot establish which trusted app loaded.

The same capture reported `/dev/qseecom` absent before Android init. An earlier capture logged `qseecom: found qseecom with version 0x1001000` and `qseecom: untested machine, skipping`. The [pinned SCM implementation](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/drivers/firmware/qcom/qcom_scm.c) checks a machine list. The [kernel QSEECom clients](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/drivers/firmware/qcom/qcom_qseecom.c) do not expose Android's 4.19 `/dev/qseecom` listener and app-loading ABI. A machine-list entry alone cannot satisfy that interface.

Both Tulip DTBs describe `qcom,prng-ee`. The handset loaded rng-core, arm_smccc_trng and qcom-rng before `prng_seeder`. The [Qualcomm driver](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/drivers/char/hw_random/qcom-rng.c) reports `TRNG support not detected` for this compatible. The seeder's hardware read failed with `ENODEV` even though Linux had initialized its own CRNG. Patch `0022-hwrng-qcom-register-prng-ee-rng` enables hwrng registration for this compatible; the kernel CI build on commits 7679c42 and 10ee80f passed (runs 50473732349 and 50479481418), but the handset has not retested it. A verified hardware entropy source remains necessary.

## Separate the first crash from crash collection

Both initial SIGABRTs precede `post-fs-data` at 21.942 seconds. Init first tried to start `tombstoned` at 22.203 seconds. The daemon exited with status 1 after the read-only diagnostic prevented directory creation. Restoring crash storage could help capture **later retries**. It cannot explain the first aborts. Other storage dependencies remain possible. The capture sets `ro.debuggable=0` and parses the adbd init file without showing the daemon starting.

The [QEMU snapshot test](../tests/qemu/snapshot.c) exercises the storage operations used by [Android 16 tombstoned](https://android.googlesource.com/platform/system/core/+/refs/heads/android16-release/debuggerd/tombstoned/tombstoned.cpp). It overlays synthetic read-only F2FS with a volatile device-mapper snapshot, tests encrypted ANR and tombstone writes as UID 1058, then destroys the mapping and compares every byte of the original. This covers filesystem operations under a test key. It does not run the Android daemon, reproduce SELinux policy or unlock user data. The phone diagnostic creates no snapshot.

## What the reference files establish

The public [Bouquet device files](https://github.com/Bouquet-Dynamic-Development/android_vendor_xiaomi_bouquet/tree/ac2cae459bdceb7055ca6201676ec2f85a62347f/proprietary/vendor) define both early service names seen in the log. Their [common vendor files](https://github.com/Bouquet-Dynamic-Development/android_vendor_xiaomi_bouquet-common/tree/7d2a1763776ffa4d29dc3be04012c1455019a58e/proprietary/vendor) provide the loader. Static ELF inspection found the following dependencies.

| Component | Evidence |
|---|---|
| Keymaster 3.0 and Gatekeeper 1.0 | The QTI service executables are ELF64. Both corresponding `lib64/hw` implementations need `libkeymasterdeviceutils.so`. Check the implementation libraries as well as the service executables. |
| `libkeymasterdeviceutils.so` | Imports `QSEECom_start_app`, `QSEECom_send_cmd` and `QSEECom_shutdown_app`. Contains `keymaster`, `keymaster64` and `/vendor/firmware_mnt/image`. |
| `libQSEEComAPI.so` | Contains `/dev/qseecom` and imports `ion_open`, `ion_alloc_fd` and `ion_close` from the ION API. Check the installed `libion.so` backend before drawing conclusions about the allocator device. A successful system DMA heap test covers only that heap. |
| `vendor.qti.hardware.qseecom@1.0-impl.so` | Imports listener registration, request/response and modified command interfaces. |

For a second comparison, nine files from the [sundrams-playground reference](https://github.com/sundrams-playground/vendor_xiaomi_bouquet-common/tree/e89da7d6ee48f0d2ead0043af604430f5fba2c19/proprietary/vendor) matched the hashes in its [device list](https://github.com/sundrams-playground/device_xiaomi_bouquet-common/blob/029a3dbbb2bdab2a34e09363090516d24db5e960/proprietary-files.txt). They comprise `qseecomd` and both ELF classes of `libQSEEComAPI`, `libkeymasterdeviceutils`, `libkeymasterprovision` and `libkeymasterutils`. These files differ from the first reference. Both sets have the same loader, firmware path and allocator indicators described above. Neither set has been matched to the installed build.

| ELF64 file relative to vendor | Bouquet SHA-256 | Second reference SHA-256 |
|---|---|---|
| `lib64/libkeymasterdeviceutils.so` | `2e4e0a7244bd76b35e6055506c5a32c6a4dbb47ec7c7743ac8971110cdb11a54` | `6b0a1020ee828cae9dd5ab035915758e34407fd7dbeea7571b67407bc4051fd2` |
| `lib64/libQSEEComAPI.so` | `a0e92923f71b3420eca4bb19ec7eb4e7b42aad834d6b437b1572e636e971a986` | `1ee138316ba09b06b7fa7c0e2c3bef5ef0308491d7792446e37d70457805b41e` |

## Legacy QSEECom compatibility work

The [request helpers](../compat/tulip/qseecom-abi.h) are exercised in tests only. [The ABI test](../tests/tulip-qseecom-abi.c) checks ten ioctl encodings and selected field offsets against the [pinned Xiaomi 4.19 header](https://github.com/INFIYCOOL/android_kernel_xiaomi_sdm660_419/blob/889ecda6e9bd0ba709ef31521b9715602dbaa9c2/include/uapi/linux/qseecom.h). Run `bash tests/test-tulip-qseecom.sh --arm` with the two ARM cross compilers and qemu-user. The script verifies the header digest and accepts a local copy through `QSEECOM_UAPI`.

* Translate 32-bit and 64-bit shared memory and listener registrations. Bound command offsets by the registered window and check the window against the supplied buffer size. The guest also checks a mapped system DMA heap allocation.
* Keep the app name intact on query and load. Treat app ID as output. Enforce a bounded name and a combined image that includes its MDT. The [4.19 loader](https://github.com/INFIYCOOL/android_kernel_xiaomi_sdm660_419/blob/889ecda6e9bd0ba709ef31521b9715602dbaa9c2/drivers/misc/qseecom.c#L2794-L2819) selects the common library by the trusted app's ELF class. A 64-bit client can request a 32-bit app.
* Keep the legacy QSEOS API version `0x14` separate from the SCM feature value `0x1001000` seen on this handset. See [vendor initialization](https://github.com/INFIYCOOL/android_kernel_xiaomi_sdm660_419/blob/889ecda6e9bd0ba709ef31521b9715602dbaa9c2/drivers/misc/qseecom.c#L9449-L9485).

### App lookup return convention

The [mainline SCM lookup](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/drivers/firmware/qcom/qcom_scm.c#L2211-L2252) returns zero for a successful lookup. The [Xiaomi ioctl](https://github.com/INFIYCOOL/android_kernel_xiaomi_sdm660_419/blob/889ecda6e9bd0ba709ef31521b9715602dbaa9c2/drivers/misc/qseecom.c#L5996-L6093) signals a resident app with `-EEXIST` after copying its ID and ELF class to userspace.

Use `tulip_qsee_query_result()` on a validated local query. A missing app (`-ENOENT` or success with ID zero) returns zero without changing the result fields. Only a successful nonzero lookup can produce `-EEXIST`. Use the class from the registered app or zero if unknown. Never infer it from the caller. The driver still needs to acquire the app reference, copy the reply and undo the reference if the copy fails.

### Current default-off driver and CI

The in-tree candidate is split across patches `0021` (misc device, resident-app lookup, shared command buffer and SCM command path), `0024` (TZ listener SCM registration/reply/deregistration), and `0025` (resume of a suspended SCM transaction). `CONFIG_TULIP_QSEECOM` remains unset in the shipped defconfig. On commit `b85edab`, workflow run [52829552851](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/52829552851) passed the pinned Xiaomi UAPI test under host, ARM32 and ARM64; prepared and compared the staged driver; verified the normal defconfig leaves the option off; then enabled it in a separate fresh Neutron tree, compiled the SCM and driver objects, linked the full AArch64 `vmlinux`, and checked the linked `tulip_ioctl` and `tulip_km_version` symbols. This is compile/ABI evidence only. It does not prove SCM calls, listener DMA ownership, Keymaster/Gatekeeper operation, or Android boot on the phone.

Cold trusted-app loading and common-library loading are not implemented: after bounded ELF/MDT validation the candidate fails closed with `-EOPNOTSUPP`. The vendor modified-descriptor commands also return `-EOPNOTSUPP`. Do not enable this driver in the product defconfig until the installed vendor ABI and a safe authenticated app/library load path are established.

## Kernel buffer and listener work

The [buffer owner](../compat/tulip/qseecom-buffer.h) imports a DMA-BUF once and keeps a reference instead of looking up the fd again after registration. Each open file needs its own slot. Taking a reference and copying the associated window happen under the same mutex. Close and replacement drop the previous reference outside the lock. An app image holds a separate temporary reference. A DMA-BUF reference alone cannot guarantee contiguous memory, a secure mapping, coherent caches or permission for secure access.

The [listener registry](../compat/tulip/qseecom-listener.h) is a host/isolated-guest state model; the production SCM-to-listener bridge is **not implemented**. `tulip_listener_receive()` has no live SCM event producer. The synchronous Keymaster SCM path returns `-EPROTO` on an incomplete/blocked transaction and retains a pending buffer without routing the listener ID/session to the registered listener. Patch `0025` does not provide a safe exchange: its pending buffer has no worker that synchronizes and delivers the request window, routes a reply to the original app-send call, or safely resolves SCM transport errors and cancellation before freeing TZ memory. The pinned Xiaomi `QSEOS_CONTINUE_BLOCKED_REQ_COMMAND` argument is an app/session ID. Patch `0024` exposes a continue helper taking the listener ID as its argument; patch `0025` separately calls continue after its listener-response SCM call succeeds. The vendor uses continue for the distinct `BLOCKED_ON_LISTENER` reentrancy flow, not to finish an `INCOMPLETE` listener response. Neither candidate path replaces the missing event/request/response exchange. A complete fix needs a lifetime-safe parked SCM transaction that routes `(listener_id, session/app_id, secure command buffer)` to its listener, performs cache sync before waking userspace, copies/validates the response, sends the TZ listener response, follows the pinned vendor result loop, and keeps all buffers pinned until confirmed completion. This missing bridge is a blocker; compile/link CI does not make `/dev/qseecom` operational. See [downstream registration](https://github.com/INFIYCOOL/android_kernel_xiaomi_sdm660_419/blob/889ecda6e9bd0ba709ef31521b9715602dbaa9c2/drivers/misc/qseecom.c#L1520-L1612), [receive](https://github.com/INFIYCOOL/android_kernel_xiaomi_sdm660_419/blob/889ecda6e9bd0ba709ef31521b9715602dbaa9c2/drivers/misc/qseecom.c#L4469-L4504) and [listener IDs](TZ_LISTENER_IDS.md).

Claiming a reply keeps the shared window busy while the SCM transport resumes; the driver calls `tulip_listener_finish()` after the resume result. A concurrent cancellation leaves the listener stopped even if the old call finishes later. Each transaction must hold its own listener reference and have exactly one transport owner. The current map helper explicitly requires a separately established secure-visibility/cache policy before handoff; the platform integration does not yet demonstrate that contract against this phone's TEE.

The [isolated guest harness](../tests/qemu/run-qsee-kernel.sh) compiles these kernel helpers only into a disposable ARM64 build. Its synthetic exporter rejects all DMA mapping requests. The fixture powers off from a late initcall. Never install this guest kernel on a phone. The Neutron build and phone patch series do not include the test hook.

Both public ARM64 loaders open the QSEECom device and check the API version before requesting the legacy ION heap mask `0x08000000`. The installed loader and allocator are still unidentified. Remaining work includes implementing the parked SCM/listener transaction exchange, secure mapping/cache/clock requirements, authenticated trusted-app plus common-library loading, modified-descriptor requests and actual vendor transaction tests. The default-off misc device is present and link-tested, but no successful TEE reply or phone operation has been established. The [optional QTI firmware layout](FIRMWARE.md) is for product builds lacking the handset's separate firmware mount.

## Compare an extracted vendor tree offline

Use the exact installed build. From the port root, with Python 3.9+ and GNU readelf, point the tool at the directory containing `etc/init`, `bin`, `lib` and `lib64`.

```sh
mkdir -p out
python3 -I -B scripts/tulip-vendor-services.py out/extracted/vendor > out/tulip-services.json
```

For a saved text tombstone or crash log, add `--tombstone out/crash.txt` before the output redirection. This compares GNU build IDs for exact vendor paths, including the library directory. The JSON includes the matched paths, observed IDs and comparison status, leaving raw crash messages out. A conflicting ID or no matching ID gives a nonzero exit status. A matching frame identifies that binary only. It cannot establish why the process aborted.

The tool reads metadata without executing the binaries. It prints partial JSON and returns nonzero for missing early service families or expected vendor paths. Init rules in other partitions, VNDK libraries, dynamically constructed paths and late loads may require manual checks. A match establishes file identity only. Look for the first matching Android crash log or tombstone to distinguish loader, service registration, allocator, trusted app and SELinux failures. The public sample lacks the platform-built HIDL interface libraries, so its inventory is partial.

The repository's generic Android product uses its own security service packages. The serial diagnostic loads the installed vendor configuration. Changes to that generic product cannot resolve a crash in the installed HALs without an appropriate integration build. No proprietary files are included here.
