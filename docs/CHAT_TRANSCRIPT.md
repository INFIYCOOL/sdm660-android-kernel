
## Session 7 (2026-12-05) - v13 docs + v14 Linux 7.3.6
- v13 was documentation only; v14 moved the base to sdm660-7.3.y 0118400a (7.3.6) with a
  rebased 0002 and a series checker. Merged the branch first (it already carried 0006/0007/0008
  and the ADB diagnostic image).
- First real phone logs: userspace at 1.9 s, eMMC HS400, DPU/DSI/GPU, USB ADB. The panel is
  Shenchao, so v14 ships boot-tulip-shenchao-test.img and CI verifies it.
- 7.3 config fallout fixed (QCE BROKEN, GSBI ARM-only, RNG -> HW_RANDOM_QCOM, haptics renamed).
- Build 0 warnings; QEMU 19 PASS; clang/GCC/QEMU CI all green; released v14-testing.
