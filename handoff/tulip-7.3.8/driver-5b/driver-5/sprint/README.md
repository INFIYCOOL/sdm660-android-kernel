# Tulip driver 5b integration

[Remaining work and owners](REMAINING.md) covers encrypted startup, device validation and beta readiness.

The candidate stays disabled by default. The ordered [12-patch series](series) targets `cba306f1193095b33c2e7ecd556689bfc54c9bc1`. The [single integration patch](rowan/tulip-5b-integration.patch) produces the same files and executable bits. Use one representation per isolated checkout. Its SHA-256 is `b9b6fecb430ba241b7196e42d01dd41721b4d04bbe197f2de59d3a36976101bd`.

| Owner | Selected work | Evidence still needed |
|---|---|---|
| Rowan | [Driver 5b](rowan/driver-5b-from-cba306f.patch), [packaging](rowan/package.py) and [handoff](../HANDOFF.md) | Kernel objects, installed HAL behavior, secure transport and cold-load contract |
| Elara | [Manual CI v2](elara/ci-v2.patch) and [optional full link](elara/FULL-LINK.md) | ARM32 execution, fresh Neutron objects and linked kernel |
| Maren | [Tulip node ownership](maren/tulip-qseecom-ueventd-from-cba306f.patch), [service identities](maren/SERVICES.md), [manifest](maren/VINTF.md), [image checks](maren/IMAGE.md) and [policy prerequisites](maren/LABEL.md) | Matching platform public policy, target-files and compiled enforcing policy |
| Lyra | [Boot diagnostics](lyra/DIAGNOSTICS.md) and [first-crash evidence](lyra/first-crash-evidence.md) | Same-boot, PID-matched first failure evidence |
| Juniper | [Decisions on local release, address limits and pending requests](juniper/README.md) | Review and compile the separate shared client accounting change before cold loading or secure shutdown |

`--shared-refs` also checks [shared references](rowan/README.md), [cold LOAD staging](rowan/cold/README.md) and [listener mapping](rowan/listener/README.md). These remain separate from the selected series. The [unload ABI follow-up](elara/ABI-UNLOAD.md) tests driver 5b specifically. Its model depends on the original per-file structures and needs adaptation before testing the shared-reference variant.

Standalone tools cover [one-build product checks](maren/preflight/README.md), [RNG metadata](elara/rng/README.md), [bounded evidence reading](lyra/bounded-reader/README.md), [two-feed correlation](lyra/two-feed/README.md) and [framework progress](lyra/late-progress/README.md). The [source review](lyra/reader-integration.md) and [policy review](maren/early-reader.md) found no confirmed early reader with access to both PID 1 activity and child errors on the installed build.

## Reproduce offline

Run from `driver-5/` with Python 3.12+, PyYAML, Git, Bash, Make, GCC and Clang with ARM and AArch64 targets. The layout tests use the installed Linux UAPI headers under `/usr/include/linux` and `/usr/include/asm-generic` and the Clang target headers. The port checkout must contain the pinned commit and saved `out/tulip-lead/qseecom.h` and `out/tulip-dec13/fsuids.h`.

```sh
python3 -B sprint/verify.py --shared-refs --images --arm64 "$(git rev-parse --show-toplevel)"
```

The verifier exports the pinned files to a temporary directory, applies the ordered patches and compares the packaged driver and nested SCM sources with the host fixtures. Reverse replay must restore all file contents and executable bits. The kernel context includes reconstructed misc fragments. `--images` additionally needs `mkfs.ext4`, `debugfs`, `img2simg`, `simg2img` and the pinned host library in `out/tulip-dec13/libselinux.so.1`. The image tests use synthetic ext4 filesystems. They check that missing policy or missing Android `checkfc` blocks a successful validation.

## Results on 14 December 2026

The final combined run passed **178 Python tests**, including the retrofit (19), HAL binaries (16), combined product (15), bounded reader (14), framework (8) and two-feed (13) suites. The single integration patch reproduced the selected series and reversed exactly. GCC and Clang passed host ABI and UBSan fixtures, including an independent check of both 4 MiB limits, exporter callbacks, cancellation and delayed teardown. Clang checked 30 static ABI comparisons per ARM target. Workflow fixtures simulate cross commands and kernel compilation. The RNG helper passed 20 synthetic snapshots and a missing-argument check.

`--arm64` uses Clang and LLD with the saved musl sysroot and `qemu-aarch64-static` under `out/adb-build/`. The ABI suite, separate unload checks, modeled driver, shared references, image layout, cold staging and listener fixtures passed as ARM64 userspace programs. The VFS fixture checks the unused release inode argument against its NULL test input. The compatibility cases still model 32-bit dispatch within a 64-bit process.

The serial and threadtime tools handled 43 synthetic `received SIGABRT` exits per HAL and preserved the first matched evidence across retries. Elara's 256 independent checks passed, including 202 synthetic streams, 8 boot boundaries, 16 PID lifetimes, 10 clocks and 20 service attribution cases. Both reference HALs use the KeymasterUtils constructor. Juniper [reported the same abort counts](lyra/reported-counts.json) on the saved serial capture. Missing reboot markers still leave boot membership uncertain. No first cause has been established on the handset.

The next required evidence is a gated fresh Neutron build with the two ARM runtime tests. The selected product also needs its matching target-files, merged Gatekeeper manifest fragments and compiled enforcing policy. See [the driver handoff](../HANDOFF.md) for missing secure operations. Keymaster, Gatekeeper, encrypted storage and normal Android startup remain unverified.
