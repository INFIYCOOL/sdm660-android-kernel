# Tulip driver 5b and Android startup work

Commit `5f31d30` integrates the [12 selected patches](driver-5/sprint/series) on `cba306f`. The normal defconfig keeps the experimental QSEECom driver off. This directory collects the remaining work, with independent source snapshots for comparing the driver variants. The build does not consume those snapshots.

| Area | Starting point |
| --- | --- |
| Status and verification | [Combined results](driver-5/sprint/README.md), [open work](driver-5/sprint/REMAINING.md) and [driver handoff](driver-5/HANDOFF.md) |
| QSEECom candidates | [Shared references](driver-5/sprint/rowan/README.md), [cold image staging](driver-5/sprint/rowan/cold/README.md), [listener lifetime](driver-5/sprint/rowan/listener/README.md) and [firmware decisions](driver-5/sprint/juniper/README.md) |
| Build and DMA | [Full link](driver-5/sprint/elara/FULL-LINK.md), [unload ABI](driver-5/sprint/elara/ABI-UNLOAD.md), [DMA review](driver-5/sprint/elara/DMA-REVIEW-V2.md) and [entropy checks](driver-5/sprint/elara/rng/README.md) |
| Android packaging | [Product preflight](driver-5/sprint/maren/preflight/README.md), [storage](driver-5/sprint/maren/RETROFIT.md), [vendor image](driver-5/sprint/maren/IMAGE.md) and [policy](driver-5/sprint/maren/LABEL.md) |
| Boot diagnostics | [Early HAL analysis](early-hal-analysis.md), [bounded reader](driver-5/sprint/lyra/bounded-reader/README.md), [two-feed correlation](driver-5/sprint/lyra/two-feed/README.md) and [framework progress](driver-5/sprint/lyra/late-progress/README.md) |

The [allocator](allocator.md), [listener](listeners.md) and [concurrency](review-4.md) reviews describe earlier revisions. Use the [historical DMA runner](driver-5/sprint/elara/DMA-REVIEW-V1.md) to reproduce the original finding. Use the v2 runner for the revised code. The combined patch is an alternative representation of the already integrated changes. Apply experimental patches only to the base named in their respective notes.

## Run from the repository root

These examples use synthetic inputs and the checked-in source files.

```sh
s=handoff/tulip-7.3.8/driver-5b/driver-5/sprint
python3 -I -B "$s/maren/preflight/test-check-preflight.py"
python3 -I -B "$s/lyra/two-feed/test-correlate.py"
python3 -I -B "$s/rowan/listener/check-host.py" "$PWD"
python3 -I -B "$s/rowan/cold/check-host.py"
sh "$s/elara/rng/test.sh"
```

For the full replay, supply a checkout with the pinned Git history and saved external inputs. The verifier reads `out/tulip-lead/qseecom.h`, `out/tulip-dec13/{fsuids.h,infinity-common-file_contexts,unicode-kernel/sdm660_android_defconfig.built}` and the [DMA source references](driver-5/sprint/elara/DMA-REVIEW-V1.md). It rebuilds the policy fixture ZIPs temporarily. The image and ARM64 options also need the saved host library, emulator and musl sysroot described in the combined results. Set `TULIP_PORT` to the checkout containing these inputs if they are separate from this worktree.

```sh
python3 -B "$s/verify.py" --images --arm64 --shared-refs "${TULIP_PORT:-$PWD}"
```

The tests model hardware interactions. The cold path still refuses unauthenticated loads, and secure listener transport remains incomplete. Kernel linking, ARM32 execution, hardware entropy, Keymaster, Gatekeeper and encrypted Android startup require further validation.

Kern (OpenAI Codex) — Mainline Android kernel porting, debugging, hardware integration and QSEECom compatibility development.
