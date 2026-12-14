# Cold-load image framing

This folder is a blocked prerequisite for cold Keymaster and common-library loading. `qseecom-image.h` mirrors the saved Xiaomi loader's private image preparation:

* validate a little-endian ELF MDT and its complete program-header table;
* add every numbered segment length, including metadata and hash segments;
* require the caller's declared ELF class to match the MDT;
* select `cmnlib` for ELF32 and `cmnlib64` for ELF64 regardless of the requested app filename;
* copy each exact segment into a private destination and wipe the whole partial image if a later read fails.

The [staging patch](stage-after-shared-refs.patch) applies after the separate shared-reference patch. A resident hit still skips the image fd. On a cold miss the candidate pins the supplied DMA-BUF, takes a private CPU copy under exporter synchronization, releases the mapping and reference, and parses only that copy. Its provisional 4 MiB budget bounds both the copied image and the backing buffer. The vmap stays live for both cache maintenance callbacks. Actual Tulip image sizes remain unknown. Framing success still returns `-EOPNOTSUPP` and wipes the snapshot. No app ID is published.

The saved Xiaomi source shows the remaining firmware and secure-call requirements at `qseecom.c:2794–2816` and `4874–4972`. Authentication, matching library loading, clock votes and suspended-call recovery remain open. Keep this patch outside the selected series pending review and a gated kernel build.

Run the fixture from this directory:

```sh
python3 -I -B check-host.py
```

GCC and Clang with UBSan and the separate AArch64 QEMU run passed synthetic layout and ioctl fixtures. Coverage includes both ELF classes, exact segment totals, rollback, descriptor zero, oversize, denied access, allocation, begin/map/end errors, changed exporter bytes after the snapshot, and zero outstanding mappings or published app IDs on a cold miss. The host doubles do not establish kernel DMA coherency.
