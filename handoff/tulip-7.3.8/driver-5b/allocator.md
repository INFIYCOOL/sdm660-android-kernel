# Tulip QSEECom allocator and buffer lifetime review

Reviewed `1b42c629487dd207638af08711bfde267e688c81` offline. All source paths are relative to the repository root. No vendor code was executed.

## Decision for the port

**Treat loading `libion.so`, allocating a buffer, and importing a DMA-BUF as three separate requirements.** Both saved vendor builds need the `libion` ABI at link time. Their allocation helper requests heap mask `0x08000000` (bit 27), maps the returned buffer and synchronizes it. The 4.19 QSEECom driver imports the exported buffer fd through DMA-BUF. It also relies on downstream exporter flags, cache behavior and secure-memory support. A successful system heap allocation alone cannot establish those properties.

The best first discriminator for the paired HAL aborts is the earliest error immediately preceding `KeymasterUtils` in the affected process. After linking, the reference start path opens `/dev/qseecom` and asks for its API version **before** calling `ion_open`. If either operation fails, that attempt cannot reach heap allocation. A failure to resolve `libion.so` itself could occur even earlier. The existing serial capture lacks that distinction.

## Evidence and reproducibility

The 4.19 revision recorded in `docs/TULIP_SECURITY.md` and `tests/test-tulip-qseecom.sh` is `889ecda6e9bd0ba709ef31521b9715602dbaa9c2`. Source line numbers below refer to the saved `out/tulip-lead/` copies. The header digest matches the pinned test. Source hashes identify the local copies without a network comparison.

| File | SHA-256 |
|---|---|
| `qseecom.c` | `08fbf68b7da3b79bbe6763c75074d8231a41850046b1335cae2f8c6999e222f0` |
| `qseecom.h` | `203c76d43129154049e207bd5a81d0871460a7b67ec1e64a3b31fc44ffc27f91` |
| `compat_qseecom.c` | `7688ee316a7f17691b05a613fcc1f735f05ef65e35175f3fd2751ed89aa87330` |

I compared `readelf -Whnd --dyn-syms`, `.rodata`, and `llvm-objdump -d --no-show-raw-insn` on `out/tulip-services/{bouquet,public-reference}/vendor/{lib,lib64}/libQSEEComAPI.so`. For ARM32 I used `--triple=thumbv7-linux-gnueabi` for Thumb code and checked imported calls against the PLT. Addresses are hexadecimal ELF virtual addresses. Helper boundaries come from branch targets. Disassembler labels extending the nearest exported function past its symbol size can be misleading.

| Reference | ABI | GNU Build ID | Allocation helper | `ion_open` | `ion_alloc_fd` | Cleanup helper |
|---|---|---|---|---|---|---|
| Bouquet | ARM64 | `6315f5816296e9323daa57b131ceb596` | `3d10` | `3d48` | `3d74` | `3ef8` |
| Second | ARM64 | `c7c3bfae719deb4aaffed95ad177aaf3` | `5d18` | `5d5c` | `5d84` | `5ef4` |
| Bouquet | ARM32 | `24d2332d822ee8e21abcda42b6585fe2` | `3970` | `398a` | `39b6` | `3ad4` |
| Second | ARM32 | `5c83e711c6764591a5bd1240df7d2d7d` | `4d94` | `4dc2` | `4de2` | `4f00` |

All four files have `DT_NEEDED libion.so`, `BIND_NOW` and strong undefined `ion_open`, `ion_alloc_fd`, `ion_close` symbols. Their device string is `/dev/qseecom`. No literal `/dev/ion` or `/dev/dma_heap` appears in these four binaries. Both sets of `libkeymasterdeviceutils.so` also need `libion.so` and `libQSEEComAPI.so`, with no direct `ion_*` imports. Both saved `qseecomd` binaries need `libQSEEComAPI.so`.

The vendor inventory returned incomplete for both samples as expected. `scripts/tulip-vendor-services.py` lines 93–100 only queues a dependency when present locally or matched by its security name filter. An absent `libion.so` can be visible in `needed` and absent from `missing_vendor_paths`. Neither reference contains the matching provider. Determining the actual backend requires the installed process's linker namespace, ABI, `libion.so` provider and relevant heap mapping. Neither the bit number nor the reserved region at `out/tulip-dec13/stock.dts` lines 714–717 establishes that mapping.

## Which calls allocate

All four libraries have four direct calls to the allocation helper. The first two columns below give ARM64 call sites, with the ARM32 checks in the final columns.

| Allocation purpose | Bouquet 64 | Second 64 | Bouquet 32 | Second 32 |
|---|---|---|---|---|
| Client command window in `__get_handle` | `3210` | `5238` | `3168` | `454e` |
| In-memory image for `start_app_V2` on a load miss | `3394` | `53b8` | `3268` | `4648` |
| File image for ordinary app or external ELF load | `3afc` | `5ad8` | `3732` | `4b6a` |
| Listener window | `4588` | `6578` | `3f02` | `53dc` |

The helper rounds the allocation to 4096 bytes, passes alignment zero, mask `1 << 27`, flags zero and an output fd pointer. Both ARM64 allocation error paths explicitly print heap number 27 (`3d9c` / `5dac`). Flags zero at the API boundary do not establish the allocator's cache or protection policy. The allocator control fd, exported buffer fd and QSEECom device fd have distinct roles.

On ARM64 the helper maps the buffer shared read/write (`3df8` / `5df8`) and issues `DMA_BUF_IOCTL_SYNC` with `START|RW` (`3e2c` / `5e2c`). Normal teardown issues `END|RW` (`3f38` / `5f3c`), unmaps (`3f90` / `5f80`), then calls `ion_close` on the exported fd and allocator fd (`3fa0`, `3fb4` / `5f90`, `5fa4`). The two sync failures share the same `start failed` text even during teardown. Use the surrounding operation to classify it. These observations describe normal flow only.

## What can trigger the shared abort

In Bouquet ARM64, `HIDL_FETCH_IGatekeeper` calls the shared `KeymasterUtils` constructor at `2dd4`. `HIDL_FETCH_IKeymasterDevice` calls the Keymaster device constructor at `9ed0`, whose `C1` body calls the same utility constructor at `64ac`. Both pass security level 1. The following addresses belong to **`libkeymasterdeviceutils.so`**. Match the build ID before interpreting a crash frame.

| Constructor evidence | Bouquet `9c2bea4febb7e347617cad5783de6520` | Second `a7e9e62ff7539c944192f6220c15ccbf` |
|---|---|---|
| `QSEECom_start_app` on `keymaster64`, then `keymaster` if needed | `23d8`, `23f8` | `23b8`, `23d8` |
| Second failure branch and `__android_log_assert` with `QSEECom_start_app failed` | `23fc` → `261c`, call `2634` | `23dc` → `2600`, call `2618` |
| `handle->ion_sbuffer handle NULL` assertion call | `2618` | `25c0` |
| First command failure / get-version status assertion calls | `259c` / `25b8` | `2588` / `25a4` |
| Later command failure / set-version status assertion calls | `25d4` / `25f0` | `25dc` / `25f8` |

Both ARM64 constructors use `/vendor/firmware_mnt/image` and request `0xa000` bytes (40 KiB) for each attempt. The ARM32 constructors also pass that size. The assertions demonstrate a possible shared startup failure before normal service registration. They cannot identify the handset's actual failure without matching frames or Android logs. A failed first attempt alone can be recovered by the fallback.

The following sequence uses addresses in **`libQSEEComAPI.so`** for Bouquet ARM64 / second ARM64.

1. `start_app` enters `__get_handle` at `4008` / `5ffc`. It opens `/dev/qseecom` at `3110` / `5130`, then queries the version at `312c` / `514c`. The failure branches lead to errors before allocation. At QSEOS API `0x14` or higher it adds `0x80` bytes (`3190–31a4` / `51b0–51c8`). For this caller that yields a **41,088-byte registered window** (`0xa080`) in a **45,056-byte allocation** (`0xb000`). This is a prediction from the reference code for the API version assigned by `qseecom.c` line 9482.
2. The app query at `3568` / `552c` needs no buffer fd. A resident app skips image staging. For a file load, `31fc` / `5224` enters the image helper. It allocates the image buffer, issues the load at `3c58` / `5c50` and cleans the staging buffer at `3d00` / `5cfc`. A V2 memory image takes a separate path. The ordinary Keymaster constructor uses `start_app`.
3. A successful app start still needs its own command window. `SET_MEM_PARAM` at `327c` / `52a4` receives the exported fd, userspace base and logical length. The listener similarly opens and queries the device, allocates its own window, then registers at `4614` / `661c`. `send_service_cmd` can obtain a temporary handle at `53dc` / `73e8` and cleans it at `554c` / `74e8`.
4. Ordinary send, receive and reply reuse their windows. Modified commands and replies carry additional caller-provided fds. None of these wrappers directly calls the allocation helper. On normal shutdown the app unload ioctl precedes cleanup and device close (`4110–412c` / `60f4–6110`). Listener unregister is at `4700` / `66f0`, with cleanup and close at `4788–4798` / `6778–6788`.

## What the pinned kernel owns

| Operation | Buffer ownership and lifetime in `qseecom.c` |
|---|---|
| Open, version and app lookup | Open allocates per-file SG metadata via QTEE shared memory (8368–8390, 492–509). Version copies a scalar (5536–5550). App lookup uses temporary QTEE storage for the name (611–629). A hit records the app and may increment a reference before returning `-EEXIST` (5996–6095). These steps take no user buffer fd. |
| Trusted app or external ELF image | When a new app needs loading, the driver imports the image fd, checks lengths and releases the mapping on exit (2832–2892, 2901–2916, 3004–3009). External ELF follows the same temporary pattern (5844–5858, 5893–5909, 5949–5954). Image lifetime ends independently of app residency. |
| Client window | `SET_MEM_PARAM` retains the mapping in `data->client` and stores the requested length (2021–2069). Commands validate that window and perform cache operations around use (3585–3636, 3736–3750, 3806–3857). Keymaster can stay resident while each client's mapping is released (3100–3103, 3153–3192). Other close paths include deferred app work and generic/service cleanup (3233–3262, 8413–8468). |
| Listener window | Registration retains a mapping on the listener (1451–1517, 1581–1606). Incomplete operations reuse it across request and reply (2118–2136, 2258–2267). Unregister queues work that waits for file release, with retry on busy. Final cleanup releases the mapping and SG metadata (1614–1666, 1695–1746, 8424–8433). |
| Modified command, listener response and QTEEC | The auxiliary fds use DMA-BUF attachment and SG mapping (3975–3995, 4118–4126, 4215–4234, 4332–4347, 7117–7205). The downstream command path uses a coherent temporary request/response copy and separate prepare and cleanup passes (4388–4441). Modified replies prepare the listener data and wake the waiting operation (5504–5521). A port must keep every required reference and DMA mapping valid until the consumer has finished, including any listener continuation. |
| Kernel-internal firmware and clients | The common libraries and kernel client buffers use `dma_alloc_coherent` via a separate helper (4708–4732, 4780–4785, 4898–4908, 4980–4983, 5145–5159, 5231–5236). These allocations are independent of the Android `libion` provider. |

`qseecom.h` lines 31–75, 102–115 and 218–236 describe the fd fields. `compat_qseecom.c` lines 24–25, 52–53, 111–116, 130–131 and 317–322 copy the same fd numbers into native requests. ARM32 translation changes layout and pointer width. The fd still has to identify an exportable buffer.

`qseecom_dmabuf_map` gets a DMA-BUF reference, attaches it to the device and maps the SG table bidirectionally (1338–1377). The reverse path unmaps, detaches and puts the reference (1380–1396). `qseecom_vaddr_map` additionally begins CPU access, maps page zero, and takes the first SG entry's DMA address and length. Teardown undoes the CPU mapping and access (1399–1449). A file size alone cannot establish a contiguous device-visible span or whole-window CPU mapping.

The driver queries downstream buffer flags on import (1256–1280). The contiguous secure-buffer path uses `ION_FLAG_SECURE`, `ion_get_flags_num_vm_elems`, `ion_populate_vm_list`, VM permissions and QTEE bridge registration (1282–1328). Bridge teardown is associated with the DMA-BUF destructor (1236–1253). Cache handling separately checks `ION_FLAG_CACHED` (1197–1233). A replacement exporter needs verified semantics for the applicable path. Neither silently assigning flags nor assuming every heap has the same secure-world accessibility is justified.

## Implications for the existing tests

* `tests/qemu/neutron.c` lines 115–169 exercise a 4096-byte system heap allocation, synchronization and numeric request translation. I additionally compiled an in-memory host harness with Clang and ran the current `tulip_qsee_window_init` and `tulip_qsee_command` helpers under LLVM `lli` for both request layouts. With a declared `0xb000` backing size and `0xa080` window, a 64-byte response ending at the logical boundary passed. Moving it forward by 1 through 3968 bytes failed every time for both layouts. A declared backing size one byte below the window also failed. This tested numeric translation using synthetic addresses. It did not exercise a DMA attachment or secure transport.
* For a future importer test, keep the image, per-client window and listener window separate. Include a resident-app case with two client windows and independent teardown. Verify that closing one client does not end the other client's mapping or app use.
* Keep `compat/tulip/qseecom-abi.h` lines 103–108 strict for split MDT images. The saved V2 in-memory loader writes zero to the MDT length (`33d0` / `53f4`) and supplies image length separately. The current helper rejects that shape. Track V2 as a separate compatibility question if an installed caller uses it. The two Keymaster references import the ordinary API only.
* For a matching crash, distinguish linker failure, QSEECom device open/version failure, image loading, `Cannot open ION device`, `ion_alloc_fd() from heap ...`, mmap/sync and `QSEECOM_IOCTL_SET_MEM_PARAM_REQ` errors. Preserve the first lower-level message for each app attempt. The saved console only proves `/dev/qseecom` was absent before Android init. An installed provider or a first-failure log is still needed to select an allocator change.
