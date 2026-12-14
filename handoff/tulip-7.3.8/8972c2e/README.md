# Tulip 7.3.8 · QSEECom kernel buffer and listener tests

[Actions run 49204556783](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49204556783) · [Security service status](https://github.com/INFIYCOOL/sdm660-android-kernel/blob/mainline-android-port/docs/TULIP_SECURITY.md)

The last phone log still ends before Zygote. Keymaster and Gatekeeper both aborted before tombstoned started. The reference loaders open QSEECom and request its API version before allocating a shared buffer. The exact abort reason and installed HAL builds remain unknown.

## What changed

* Each client or listener keeps a kernel reference to its imported DMA-BUF. Closing and reusing the fd cannot redirect an existing import. A rejected replacement leaves the old window intact. Each active request holds an additional reference.
* Listener IDs stay reserved during registration and shutdown. Receiving and replying operate on one referenced registration. Cancellation wakes blocked workers. Reuse of a numeric ID cannot redirect operations through an old reference.
* Consuming a reply retains the window through transport completion. A cancelled registration stays stopped if completion arrives late. Competing receivers retry a lost claim.
* The first isolated guest run failed its final release counter. The harness now drains PID 1 task work and delayed file releases before checking the count. The [following run](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49203868605) verified the fix.

## Evidence and limits

The isolated guest builds the pinned 7.3.8 source with a minimal ARM64 configuration and a test exporter that refuses DMA mappings. The Neutron guest separately runs the existing phone kernel on a virtual board with a test init. Neither guest executes a trusted app. The test hook powers off its guest during initialization and is excluded from the phone build.

At commit 8972c2e all nine kernel checks passed. The 57 Neutron checks passed with zero failures, using the same kernel, modules and built configuration hashes as the 16ad5fe review. The source preparation step still reports an existing trailing blank line in patch 0013.

```text
TULIP-BUFFER: PASS two clients and bounded window
TULIP-BUFFER: PASS fd reuse, independent image and atomic replacement
TULIP-BUFFER: PASS listener isolation and exact release counts
TULIP-BUFFER: PASS registration reservation, rollback and activation
TULIP-BUFFER: PASS exclusive listener IDs and routed replies
TULIP-BUFFER: PASS interrupted receive and retry
TULIP-BUFFER: PASS competing receivers consume two separate requests
TULIP-BUFFER: PASS window held through resume and cancellation
TULIP-BUFFER: PASS cancellation of blocked receive and reply, safe ID reuse
TULIP-BUFFER: OK
```

## Next kernel work

1. Establish how the installed allocator and firmware negotiate shared memory. Verify the actual device, address width and supported secure sharing path. Map each pinned buffer for the correct device and reject incompatible spans. Exercise map failure, rollback, cache synchronization, clock votes and deferred unmap with synthetic data.
2. Connect secure registration and deregistration with explicit error handling. Keep the ID and mapping reserved while a busy response leaves ownership unresolved. Implement one-file ownership checks and modified-fd handling before exposing a userspace ABI.
3. Validate real Keymaster and Gatekeeper operations. Check encrypted data, hardware entropy, cache and persist, then tombstoned, Zygote, System Server and Android ADB.

There is no new phone image in this batch. The prior Shenchao diagnostic keeps eMMC read-only. No phone interaction, ROM build, main-branch change or release was performed.
