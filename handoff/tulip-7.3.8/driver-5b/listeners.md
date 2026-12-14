# Tulip 7.3.8 listener priorities

Static review of saved 4.19 sources in `out/tulip-lead` and init references in `out/tulip-services`. Line numbers without filenames refer to `qseecom.c`. Tests below are proposed.

## P0 — Listener ABI and ownership

* Support magic `0x97`, version query 10, register 1, receive 5, reply 6 and unregister 2. Registration supplies ID, buffer fd, base and size. Receive, reply and unregister take no payload. Translate native and compat layouts separately (`qseecom.h` lines 31–36, 305–336, `compat_qseecom.c` lines 546–571, 649–664). The reference reports API `0x14` (5536–5550, 9482).
* Accept registration on a generic open file. Repeat on that file returns `-EINVAL`. Another file claiming a live ID gets `-EBUSY`. A pending removal causes an interruptible wait for the downstream pending list to drain (1528–1573, 7615–7654). For 7.3.8 reserve each ID through registration and teardown, recheck after waking, and publish only after secure acceptance. Registration owns its mapped window and SG metadata (1451–1517, 1580–1611).

## P0 — Wait, reply and teardown

* Incomplete secure calls identify a listener. Make the shared request CPU-visible and wake its receiver. Receive consumes the ready flag once, with `-ERESTARTSYS` on interruption and `-ENODEV` on abort (2118–2139, 4460–4504). Reply wakes the waiting caller, which cleans the buffer and resumes secure processing. A second incomplete result can request another round (2174–2217, 2258–2267, 5416–5435). App load and service commands also use this path (2930, 3543–3552).
* The serialized path uses a global reply flag. Reentrant processing checks the listener flag, releases both locks across the wait and wakes clients waiting for that listener to become free (2072–2089, 2375–2391, 2521–2545, 2590–2599). Bind each reply to its owning file and current pending request. Hold a reference across waits and reject unsolicited or repeated replies.
* Explicit unregister marks both sides aborted, wakes both queues and queues removal once. Final file release wakes the worker, which waits for release and retries secure `-EBUSY` (1671–1756, 8424–8433). Secure deregistration and draining precede normal unmap and metadata release (1614–1666). Keep mappings and ID reserved while secure ownership is uncertain. Provide cancellation independent of final release for blocked ioctls.

## P1 — Secure and service dependencies

* Registration chooses address width by secure firmware version and falls back from the SMCInvoke variant only on `-EOPNOTSUPP` (685–725). Check whitelist support and device clock/reentrancy configuration (9485, 9509–9520). The ordinary reply path votes `CLK_QSEE` for RPMB and SSD, the reentrant path for RPMB only (87–88, 2252–2256, 2293–2296, 2583–2587, 2651–2652, 5553–5559). Tulip's effective configuration remains unverified.
* Modified replies 21/36 require auxiliary fd and offset handling. Service command 16 uses a separate generic handle with a client window (`qseecom.h` lines 218–222, 353–354, 368–369, 395–396, driver lines 3452–3507, 5504–5521, 7824–7838, 8034–8051). Return an explicit error for unsupported operations.
* The HIDL service starts at init (`bouquet/vendor/etc/init/vendor.qti.hardware.qseecom@1.0-service.rc` lines 8–14). The separate daemon starts at post-fs before the listener property wait (`public-reference/init.target.rc` lines 56–58, 151–154). Secure filesystem storage is created later at post-fs-data, and charger mode stops the daemon (`public-reference/init.qcom.rc` lines 200–216, 540–542). Property completion alone cannot establish secure readiness.

## Safe tests in order

Use isolated KUnit or guest fixtures with synthetic buffers, a scripted test transport and bounded waits. Keep physical storage and secure firmware out of the test.

1. Check both ABI layouts, invalid handles, same-file and competing registrations, failed registration rollback and retry after removal.
2. Exercise request-before-wait and wait-before-request, two incomplete rounds, concurrent IDs, same-ID serialization, wrong-owner and duplicate replies.
3. Interrupt receive, unregister during both waits, repeat unregister, simulate daemon exit and restart, then inject busy deregistration followed by success. Assert all waiters finish, stale replies cannot complete a new registration, and cleanup occurs once.
4. Verify clock and cache ordering on success and failure, both reentrancy modes, unsupported transport, modified replies and service-command continuation. Require balanced references and clock votes.
