# Shared resident Keymaster references

The [follow-up](shared-refs-after-5b.patch) applies on top of driver 5b and stays outside the selected series pending the gated compile. Run `python3 -B sprint/verify.py --shared-refs "$(git rev-parse --show-toplevel)"` from `driver-5/` to include it.

Xiaomi `out/tulip-lead/qseecom.c` lines 2840–2859 and 6024–6089 count resident LOAD and QUERY clients by app ID. Lines 3100–3104 and 3172–3183 keep Keymaster in secure memory and release client buffers. This follow-up tracks the number of local users of an SCM app ID. Zero users clears only the local slot. This count provides no authority to shut down an app, and excludes other SCM users and firmware owners.

The two supported names can share one ID. Each file keeps its exact lookup name to recheck the ID before a send. I chose two embedded slots per device to bound memory and avoid allocating during lookup. A third distinct ID while both slots remain live returns `-EBUSY`. A changed ID on send still returns `-ESTALE`. The active device reference outlives the file’s slot. The device mutex serializes lookup, reservation and final decrement. User copy runs outside that mutex, with one reservation held until publication or rollback.

The host fixture exercises both dispatch layouts, copy failures on first and shared reservations, a peer closing during failed copyout, ID changes, counter overflow, full slots, reuse, repeated release, pending replies and offline close. The interleaving is deterministic. Actual kernel scheduling, SCM behavior and the new includes still need validation. Future secure shutdown would require ownership and completion evidence beyond local client accounting.

## Cold-load prerequisite

[`cold/`](cold/) is a separate, unselected image-framing fixture. Its private header validates the saved Xiaomi convention of an ELF MDT followed by every numbered segment, selects `cmnlib` for ELF32 and `cmnlib64` for ELF64, and wipes a partial destination after a later segment read fails. GCC UBSan, Clang and ARM64 QEMU all pass the synthetic class, exact-length, rollback, truncation, overflow and capacity cases.

The [separate staging patch](cold/stage-after-shared-refs.patch) connects this helper to the cold LOAD path in a private driver copy. It imports a readable DMA-BUF and validates a private snapshot. It still fails closed after validation. The saved source establishes the image framing and `TZ_OS_LOAD_SERVICES_IMAGE_ID`, but the matching Tulip firmware, complete mainline transport contract, cache and clock behavior and secure completion semantics are unavailable. Keep cold loading disabled until those are independently established and the gated kernel compile passes.
