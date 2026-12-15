# Tulip Keymaster firmware inventory

Run on Linux with Python 3.10 or newer. Supply the extracted `image/` directory from one independently identified Tulip build. The scanner checks only direct children and leaves the input in place.

```sh
python3 -I -B inventory.py "$IMAGE_DIRECTORY"
python3 -I -B test-inventory.py
```

The tool emits one JSON object. Exit 0 requires `layout_complete` to be true. Exit 1 means incomplete, invalid or unavailable evidence. Exit 2 indicates incorrect usage.

## Reading the result

At least one of `keymaster` or `keymaster64` must be complete. The MDT ELF class determines the app's `requires` field. ELF32 selects `cmnlib` and ELF64 selects `cmnlib64`, regardless of app filename. Each library must have the indicated class. An app's `status` covers its own files. Its `dependency` reports the required library's status. A missing library blocks the overall result even when the app itself is complete.

For every supplied set the tool checks little-endian ELF identification, the program table bounds and stride, and 1–100 numbered files starting at `.b00`. Each file must have exactly its program header's `p_filesz`, including metadata, hash and zero-length pieces. The segment total must be positive. MDT plus segments must fit an unsigned 32-bit length. `missing`, `extra` and `wrong_length` contain zero-based segment indices. `image_bytes` uses the declared sizes. `within_4mib` compares that total with Rowan's provisional staging budget. This flag is informational because the inventory cannot establish backing-buffer capacity.

The inventory treats partial alternate sets, orphan pieces, extra indices, noncanonical numbered names, links and special files as blockers. It checks selected inode metadata again before reporting. Use a stable extraction because these comparisons cannot guarantee an atomic snapshot. Files outside the four allowed sets, including a separate Gatekeeper app, are outside this check.

Only the required MDT layout fields are read. Numbered files are checked by metadata. The report omits paths, arbitrary filenames, hashes and file contents. A complete layout cannot establish common origin, payload integrity, signatures, vendor loader selection, installed availability or secure-world acceptance. No image is assembled or loaded.

## Evidence

The branch's `scripts/tulip-firmware-sets.py` lines 11–51, 80–86 and 134–151 describe the secure image layout and class checks. [Rowan's cold-load reference](../../rowan/cold/README.md) cites the Xiaomi loader and documents the provisional budget. Its `qseecom-image.h` lines 19–108 define the count, length and dependency checks.

All 14 synthetic tests passed, including swapped filename and ELF class, missing and wrong-class libraries, segment boundary cases, changed inputs and a check that the inventory opens only MDT files. A separate comparison against `segments(header, True)` in the branch's `scripts/tulip-firmware-sets.py` matched the ELF class, segment count and total bytes for 12 synthetic layouts. Those included both classes, zero-length pieces, nonzero table padding and 100-entry tables. No product firmware was used.
