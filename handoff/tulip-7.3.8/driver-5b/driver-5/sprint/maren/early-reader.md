# Juniper — enforcing user build, first HAL failures

**No authorized reader for the first `early_hal` window is established by the saved sources.** The reference requests `logd` early. An existing Android log reader appears in policy, but its process starts later. Keep instrumented collection pending evidence from the matching user product.

## Readers and permitted sources

Paths under `out/` refer to saved source references from different trees. They do not establish the installed policy.

| Reference domain | Evidence and limit |
| --- | --- |
| `system_server` | `out/audit-1212/system_server.te` lines 978–984 explicitly call `read_logd(system_server)`. Zygote starts after `post-fs-data`. This rule gives no assurance of an active reader at the first abort or of retained records later. |
| `init` | `out/tulip-738/init.te` lines 125–127, 540–551 and 761 allow writes to `/dev/kmsg` (`kmsg_device`), opening and reading `/proc/kmsg` (`proc_kmsg`) for `logd`, and `syslog_read`. These are kernel sources. A child service needs its own authorization. Kernel ingestion by `logd` and preservation of PID 1 identity remain unknown. |
| `logpersist` | The `init` transition through `logcat_exec` is inside `userdebug_or_eng` in `out/tulip-738/init.te` lines 28–30. That transition is unavailable on `user`. |
| `mediaextractor`, `mediaswcodec` | Generic `android/device/generic/sdm660/shared/sepolicy/memfd.te` lines 10–12 and 20–21 allow `logdr_socket` socket-file write and stream `connectto` to `logd`. Neither early startup nor access to other processes’ records follows from these rules. |

`out/tulip-dec13/aosp-file.te` lines 340–341 and 571–573 declare `logcat_exec` and the distinct `logd_socket`, `logdr_socket` and `logdw_socket` types. The reader endpoint to verify is `/dev/socket/logdr` with type `logdr_socket`. `write_logd(domain)` in `out/audit-1212/domain.te` lines 120–121 covers producers. The matching socket mapping, `logd` service configuration and cross-UID buffer authorization are missing.

## Evidence needed from the selected product

1. Verify the effective file contexts and compiled process transitions for both QTI services and the proposed reader. `out/tulip-dec13/infinity-common-file_contexts` lines 329 and 334 map the QTI Keymaster 3.0 and Gatekeeper 1.0 executables to `hal_keymaster_qti_exec` and `hal_gatekeeper_qti_exec`. Their `out/tulip-services/bouquet/vendor/etc/init/*-service-qti.rc` files specify `early_hal`, system UID and no `seclabel`. The candidate process domains `hal_keymaster_qti` and `hal_gatekeeper_qti` remain unconfirmed. The reader executable, entrypoint and resulting domain are unknown.
2. Establish an existing reader’s start trigger, socket permissions, UID and groups, and `logd` authorization for the required HAL records in `main`, `system` and `crash`. Confirm readiness before `class_start early_hal`. `out/audit-1212/core-init.rc` lines 436–437, 516–527, 617–624, 645–675 and 1088–1094 place the first `logd` request before the HALs and `tombstoned` and Zygote afterwards.
3. Verify PID 1 start and exit attribution separately. `out/audit-1212/core-init.cpp` lines 974–977 select kernel logging. Follow [Lyra’s acceptance criteria](../lyra/reader-integration.md) for either one proven stream or separately authorized kernel and Android sources with verified common boot and time alignment. Missing boundaries or child errors leave attribution unknown.

Preserve enforcing SELinux, encryption and read-only storage. This was a source review only. No policy changes or captures were used.
