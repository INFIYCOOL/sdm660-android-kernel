# Independent DMA review of the revised candidates

Run `python3 -I -B check-dma-review-v2.py` from `driver-5/sprint/elara/`. Both GCC and Clang passed with warnings as errors and UBSan. The runner applies the current cold patch to a private copy of shared refs, checks reverse applicability, compares the staged files with the cold work tree and checks Bash syntax. It reuses the original declaration extractor for ten saved DMA-BUF APIs. `dma-review-v2.c` exercises the extracted `tulip_stage_image` and the current listener helpers directly. The historical runner remains `check-dma-review-v1.py`.

| Reviewed input | SHA-256 |
| --- | --- |
| `rowan/cold/stage-after-shared-refs.patch` | `5d047bf013609d71ad02fd0cc2a909a8f2401ad87967bb2893a23f2f52f18515` |
| `rowan/cold/work/compat/tulip/tulip-qseecom.c` | `450a09b8101659d5f1550096468c2988322685cdde630a75f82335edcb61cf20` |
| `rowan/listener/qseecom-listener-map.h` | `948d19ebe9512b5898cf85c6f731e7bb9a7cea6047716944690e8ea50893b156` |
| `out/tulip-lead/refs/dma-buf.h` | `a2f08d4d8e4b99943f8f53a0c25943d9c09ecd6f9d052525daed5283822e9092` |

## Observed behavior

- Both helpers accepted a 4 MiB backing buffer. They returned `-E2BIG` for 4 MiB plus one byte and 8 MiB before image allocation or listener attachment. This covers the original 116-byte image and a 4096-byte listener window. An oversized declared image failed before fd import. Valid 4 MiB image framing still returned `-EOPNOTSUPP` as intended.
- Cold driver lines 199–234 kept the vmap live across both `DMA_FROM_DEVICE` callbacks. Failed vmap skipped begin. Failed begin skipped copy and end. Failed end propagated `-EIO`. Each path released the mapping, reference and private allocation it acquired.
- Both listener ioctl layouts began `DMA_BIDIRECTIONAL` access before READY. Interrupted waits retained the same interval. Two successive replies each closed it once before returning to the worker. Cancellation inside begin or end prevented a successful handoff.
- Cancellation during registration retained the mapping through late acceptance and busy deregistration. During delivery, repeated stop and early deregistration left the CPU interval and mapping intact. After confirmation of drain, unmap preceded detach. A retained listener reference kept the buffer alive after ID removal until the final put.

## Worker integration findings

1. A failed begin returns the error with the map still ACTIVE and the listener IDLE at map lines 154–173. No READY or end occurs. If abandoning the operation, the worker must call `tulip_map_stop` and arrange deregistration.
2. If cancellation during begin prevents publication and the balancing end also fails, `tulip_map_post` returns `-ENODEV` from publication. The end error causes DRAINING. Record the secondary error separately if the worker needs to distinguish this case.
3. An end failure while consuming a reply stops the listener and preserves `in_flight`. During cancelled drain, a failed end makes the first `tulip_map_complete` return `-EIO` with `cpu_access` cleared and deregistration still busy. After confirming quiescence, the next completion returns `-ENODEV` and clears `in_flight` without another end. Require confirmed deregistration before release. These transitions are in map lines 139–151 and 179–237.

The fixture models one worker and injects cancellation synchronously. The worker supplies the drain signal. Both ioctl encodings ran on the host. Kernel scheduling, device fences, real cache coherency and transport completion remain unverified. The cold checks cover image staging only. The separate send path at driver lines 407–435 retains its earlier callback order.
