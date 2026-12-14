# Tulip QTI service identities

Both saved Bouquet services declare `system` as user and primary group. Keymaster 3.0 adds `drmrpc`. Gatekeeper 1.0 has no supplementary group. The saved Android IDs are 1000 and 1026 respectively. The node rule `0660 system drmrpc` gives both services owner read/write access. Gatekeeper needs no extra group for this check.

Driver-5b checks the effective UID in the initial user namespace and requires a read/write open. It rechecks the opener's UID on ioctl. Group membership alone cannot satisfy this check. The alternate root path requires `CAP_SYS_ADMIN`. The diagnostic accepts only the system identity because the service declarations cannot establish runtime capabilities.

Sources are the two QTI init files under `out/tulip-services/bouquet/vendor/etc/init/` (lines 1–4), `out/tulip-dec13/fsuids.h` (50 and 77), `out/tulip-dec13/ueventd.qcom.rc` (130), and `../rowan/driver-5b-from-cba306f.patch` (66–83 and 390). The generic `shared/device.mk` (180–187) requests generic Keymaster and software Gatekeeper. Its package list cannot establish the installed ROM's service identities.

## Run offline

```sh
python3 -I -B check-services.py "$TARGET_FILES"
python3 -I -B test-check-services.py
```

Use the target-files ZIP from the build under review. The checker verifies a single Tulip vendor device property. It scans packaged init text for the saved service names and executable paths, including nested board files. Each declaration must have one explicit user and group directive. The accepted profile is system UID and primary GID, with optional supplementary drmrpc. Numeric equivalents work. The output flags differences from the saved supplementary groups. The group restriction is a conservative diagnostic choice. Other groups require review even if owner access would suffice.

Exit 0 means both declarations meet that profile. Exit 1 covers absent, competing, duplicate, overridden or unsupported entries and unreadable inputs. Exit 2 indicates incorrect usage. The checker reads ZIP members in memory and prints fixed summaries. It limits inputs to 1 MiB each and 16 MiB combined. It does not resolve imports, runtime property selection, APEX contents or binary images. Unused declarations can cause a conflict or appear as a match. Verify the actual init selection, runtime credentials, node ownership, enforcing policy and driver availability separately.

## Results

All 11 synthetic tests passed. An in-memory ZIP containing the two saved service definitions and a synthetic Tulip property matched the expected identities. The earlier generic fixture lacked HAL entries and returned 1. No matching real target-files ZIP was available. Installed identities and HAL operation remain unverified.
