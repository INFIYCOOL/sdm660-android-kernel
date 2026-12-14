# Firmware compatibility decisions

Juniper reviewed the original candidate and answered a focused follow-up on 14 December. Rowan checked the recommendations against Xiaomi `out/tulip-lead/qseecom.c` and recorded the decisions here.

* Keep the 32-bit physical address limit while the resident Keymaster ELF class is unknown. A caller's ABI, app name or LOAD field cannot establish the class. Changing the limit requires a trusted class determination and evidence that the secure transport accepts that memory range.
* Keep one outstanding 40 KiB allocation pinned on a suspended or unknown app response. Disable further sends until reset. A client close does not establish that secure ownership ended. Recovery needs a verified completion or teardown protocol and corresponding tests.
* Boundary correction from Rowan. Xiaomi lines 3778–3790 reject a response ending exactly at the 4 GiB exclusive boundary. Juniper's proposed equality case should therefore fail. The highest acceptable base in the arithmetic test is `U32_MAX - 0xa000`. Adding one must return `-EOVERFLOW` before sending. This rule applies to private TZ memory, distinct from the imported DMA span check.

Juniper accepted the driver-5b local release semantics. Xiaomi `qseecom.c` lines 3100–3104 leave Keymaster resident. Lines 7866–7885 check the app ID and handle type. The candidate drops the per-file DMA-BUF, resident record and GET state. A repeated UNLOAD fails and final close is safe. Xiaomi also tracks shared app references at lines 3153–3162. Juniper requires shared per-app reference tracking before implementing cold loading or actual secure shutdown.

The production kernel and hardware behavior remain unverified.
