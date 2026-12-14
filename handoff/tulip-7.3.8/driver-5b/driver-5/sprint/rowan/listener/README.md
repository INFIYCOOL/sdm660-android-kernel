# Listener mapping and cancellation

This standalone candidate extends the pinned `qseecom-listener.h` routing helper. The selected driver still rejects listener ioctls. Run `python3 -I -B check-host.py "$(git rev-parse --show-toplevel)"` here for the deterministic host fixture. `sprint/verify.py --shared-refs --arm64` also exercises it with AArch64 userspace QEMU.

## Lifetime contract

One transport worker owns every map transition and retains the registry and device. Asynchronous cancellation uses `tulip_listener_cancel` on a separately retained listener reference. It must be able to wake the worker without waiting for its ioctl lock. Callers must serialize admission against shutdown and account for all outstanding mappings, including unresolved registrations.

1. Prepare reserves the ID, pins a readable and writable DMA-BUF, attaches it and checks a single mapped segment. The per-buffer 4 MiB cap and strict 32-bit exclusive-end check are provisional. A valid DMA address does not establish secure visibility.
2. Establish secure visibility, address width, clocks and cache policy before registration. A lost response retains the reservation and mapping. A definitive rejection rolls them back. A late acceptance after cancellation requires deregistration.
3. Establish producer completion and any required fences before posting. CPU access begins before READY. An interrupted reply wait retains that interval. A successful reply closes CPU access before the worker may resume transport. On failed synchronization, suppress resume and drain. Recheck cancellation at the serialized handoff.
4. Complete only after the transport has finished, including for aborted requests. After cancellation, first stop the CPU users and confirm that no transfer can still use the mapping. A STOPPED state alone proves neither condition. Busy or ambiguous deregistration keeps the ID, attachment and reference. Only confirmed deregistration after drain releases them.

The [independent review](../../elara/DMA-REVIEW-V2.md) verified two worker obligations. A failed begin leaves the map active, so an abandoned request needs explicit stop and deregistration. A failed end during cancelled drain leaves the transfer outstanding. Once quiescence is confirmed, complete again without issuing another end. A failed end while unwinding cancellation can leave the map draining even when the returned error reports only cancellation.

## Integration limits

GCC and Clang UBSan exercise both ioctl layouts, failed attach and map, limits, cancellation during registration, delayed replies, interrupted waits, cache failures, busy teardown and stale ID reuse. The doubles exercise sequential transitions. They cannot demonstrate kernel scheduling, fences, secure memory visibility or actual SCM completion. The original independent review applies to the [saved earlier snapshot](../review-v1/), before the backing cap and CPU intervals were added.

Before kernel integration, stage both listener headers, add an aggregate mapping budget and provide a transport worker with verified registration, reply, reset and deregistration semantics. The 12-patch series intentionally omits this worker and helper. A real kernel build and enforcing handset test are still needed.
