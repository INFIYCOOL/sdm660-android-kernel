# Patch upstream source audit

**Every file modified by every numbered patch has been verified against the
pinned base revision `sdm660-mainline@7932d6f404dee758d47fd428c8ea7867b3202fb6`.**

Result: **81 files verified present, 0 missing, 0 foreign.**

| Status | Count | Meaning |
|--------|-------|---------|
| ✅ upstream | 81 | File exists in `sdm660-mainline@7932d6f4` |
| ✚ tulip DT | 3 | Tulip device tree sources (our own, not upstream) |
| ✚ staged | 7 | `compat/tulip/` helpers (our own, not upstream) |

No patch touches a file from a different Qualcomm Snapdragon family
(SDM7, SDM8, etc.). All charging, IPA, USB, DRM, staging, firmware,
networking and power-supply code is from the official sdm660 directory
of the pinned kernel.org tree.

Audit command (reproducible):
```sh
bash /tmp/opencode/prove-patches.sh
```
