# TZ listener SCM IDs (from the vendor header)

Recovered 2026-12-21 from the Xiaomi 4.19 vendor tree
`INFIYOP/android_kernel_xiaomi_sdm660_419` @ `back-susfs-bakasu-test`,
`include/soc/qcom/qseecomi.h` (sha256 recorded at the end of this file).
This is the header `out/tulip-lead/qseecom.c` includes as
`<soc/qcom/qseecomi.h>`; it was previously missing from the extracted
reference files, which is why the invoke IDs were listed as unknown.

The header defines the IDs symbolically:

	#define TZ_SYSCALL_CREATE_SMC_ID(o, s, f) \
		((uint32_t)((((o & 0x3f) << 24) | (s & 0xff) << 8) | (f & 0xff)))

with `TZ_OWNER_QSEE_OS = 50`, `TZ_SVC_LISTENER = 2`. Parameter IDs pack the
argument count and per-argument types (VAL = 0x0, BUF_RW = 0x2).

## Resolved values

| Macro | SMC ID | Param ID (arginfo) |
|---|---|---|
| `TZ_OS_REGISTER_LISTENER_ID` | `0x32000201` | `0x3` (VAL, BUF_RW, VAL) |
| `TZ_OS_REGISTER_LISTENER_SMCINVOKE_ID` | `0x32000206` | `0x3` |
| `TZ_OS_DEREGISTER_LISTENER_ID` | `0x32000202` | `0x1` (VAL) |
| `TZ_OS_LISTENER_RESPONSE_HANDLER_ID` | `0x32000203` | `0x2` (VAL, VAL) |
| `TZ_OS_CONTINUE_BLOCKED_REQUEST_ID` | `0x32000204` | `0x1` (VAL) |
| `TZ_OS_CONTINUE_BLOCKED_REQUEST_SMCINVOKE_ID` | `0x32000207` | `0x1` |
| `TZ_OS_LISTENER_RESPONSE_HANDLER_WITH_WHITELIST_ID` | `0x32000205` | `0x4` (VAL, VAL, BUF_RW, VAL) |

All listener calls use the TZSCHEDULER service (owner `TZ_OWNER_QSEE_OS`,
svc `TZ_SVC_LISTENER`); the vendor driver invokes them through
`qseecom_scm_call(SCM_SVC_TZSCHEDULER, 1, ...)`. The vendor uses the
SMCINVOKE variants when `qseecom.smcinvoke_support` is set and falls back to
the legacy IDs on `-EOPNOTSUPP` (register) or any failure (continue).

## Vendor call semantics (out/tulip-lead/qseecom.c)

- Register (`qseecom_register_listener`, ~1520): map the listener DMA-BUF fd,
  send `(listener_id, sb_ptr, sb_len)`; the secure buffer stays mapped until
  deregistration.
- Receive (`qseecom_receive_req`): blocks on `rcv_req_wq`; the TZ sets
  `rcv_req_flag` when a client send blocks on the listener.
- Reply (`QSEOS_LISTENER_DATA_RSP_COMMAND`, ~727): send
  `(listener_id, status)` with the response-handler ID.
- Continue blocked request (~2400): `(app_or_session_id)`, retried with the
  app ID when smcinvoke is unsupported. Loops while TZ returns
  `QSEOS_RESULT_BLOCKED_ON_LISTENER`.
- Deregister (~1614): `(listener_id)`; the secure buffer is unmapped only
  after the call returns.

## Local copy

`/tmp/opencode/tz/qseecomi.h`, sha256
`889ecda6e9bd0ba709ef31521b9715602dbaa9c214c85750d716a2f7ac3d8c43f12a73a654bffac7a5ea27e5de0405dd886b17c1`.
Fetch again with:

	curl -fsSL https://raw.githubusercontent.com/INFIYOP/android_kernel_xiaomi_sdm660_419/back-susfs-bakasu-test/include/soc/qcom/qseecomi.h
