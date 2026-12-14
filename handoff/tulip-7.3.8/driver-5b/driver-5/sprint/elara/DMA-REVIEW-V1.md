# Reproducing the historical DMA review

From `driver-5/sprint/elara/`, run `python3 -I -B check-dma-review-v1.py`. The original findings remain in `DMA-REVIEW.md`.

The runner checks SHA-256 digests for eight inputs from `sprint/rowan/review-v1/`, the original checker and C fixture, `driver-5/work/compat/tulip/qseecom-listener.h`, and four saved kernel references. It reverses the cold patch on a private copy and checks the recovered driver and preparation script against their original hashes. The original checker then replays the patch there. Changes to Rowan's working `cold/`, `listener/` or `shared-refs/` directories do not affect the replay. The temporary tree is removed on exit.

GCC and Clang with UBSan reproduced the 116-byte image reaching the vmap double with an 8 MiB exporter, the cold cleanup cases and both listener ioctl encodings. Separate negative checks on disposable copies rejected a changed patch, a changed listener map and a missing image header. These are historical userspace results. They do not assess subsequent fixes or establish kernel compilation or DMA coherency.

## Target header evidence

The reference paths below are relative to the port's `out/tulip-lead/refs/`.

| Use | Saved evidence | Action for integration |
| --- | --- | --- |
| `struct dma_buf`, `buf->file` and DMA-BUF APIs | `dma-buf.h` lines 294–308 and 556–596 | Include `<linux/dma-buf.h>` where using those types and functions. The historical `qseecom-buffer.h` does so at line 5. |
| `FMODE_READ`, `FMODE_WRITE` and `file->f_mode` | `include_linux_fs.h` lines 108, 110 and 1259. `dma-buf.h` line 22 includes `<linux/fs.h>`. | Prefer a direct `<linux/fs.h>` include where testing the mode bits. The cold driver already has it at line 8. The listener map receives it through `qseecom-listener.h` → `qseecom-buffer.h` → `<linux/dma-buf.h>`. |
| `DMA_BUF` symbol namespace | `drivers_dma-buf_dma-buf.c` lines 855, 875, 1086, 1114, 1288, 1342, 1558, 1586, 1710 and 1750 export the ten reviewed APIs with `EXPORT_SYMBOL_NS_GPL`. `system_heap.c` lines 22 and 547 show the module include and quoted import. | Keep `<linux/module.h>` and `MODULE_IMPORT_NS("DMA_BUF")` in the consuming driver. The snapshot's `tulip-qseecom.c` lines 13 and 569–570 already include the header, import the namespace and declare GPL. |

The include conclusions come from saved source inspection. The host model substitutes the file-mode definitions and uses extracted DMA-BUF prototypes. It cannot validate the complete target include tree or module checks.
