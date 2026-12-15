# Tulip common-library descriptor model

`cmnlib-model.h` builds a host-side descriptor from synthetic image metadata and
classifies a response. It has no transport and rejects kernel inclusion. The saved
Xiaomi driver establishes the symbolic selector and argument order. Two Android
MSM headers agree on the numeric encoding. The matching Xiaomi private header
and Tulip firmware behavior remain unverified.

## Reproduce the checks

Keep this directory together under
`handoff/tulip-7.3.8/driver-5b/driver-5/sprint/elara/cmnlib/`. Run from here.

```sh
python3 -I -B check-cmnlib.py
```

The runner uses Python 3 standard library modules, GCC and Clang in `/usr/bin`,
host C headers and linker, and both compilers' UBSan runtimes. It creates and
executes temporary host binaries under this directory, then removes them. The
only required project input outside this directory is the committed
`../../../kernel-base/drivers/firmware/qcom/qcom_scm.c`. The runner checks its
SHA-256 and the two bundled header excerpts before extracting the result, owner
and service enums. No network, firmware or kernel build is needed.

Expect `SKIP external Xiaomi source comparison` followed by two PASS lines per
compiler. Tests cover the packed request sizes, descriptor fields, ordered
arguments, unused slots, length and address bounds, unchanged output on error
and nine response cases. To also compare the pinned Xiaomi source, pass it as
the only argument.

```sh
python3 -I -B check-cmnlib.py /path/to/tulip-lead/qseecom.c
```

That check compares the selectors, width threshold and branches, argument and
response assignments, and common-library result cases. It checks source text
and does not execute vendor code. A digest mismatch requires source review.

## Request contract

For QSEE versions above `0x400000`, Xiaomi chooses `cmnlib` for an ELF32 app
and `cmnlib64` for ELF64. The app's ELF class selects the library independently
of caller width. Below `QSEE_VERSION_40` (`0x1000000`) the request carries a
32-bit address. At and above it the address is 64 bits. Both lengths are 32 bits.

Xiaomi's scheduler wrapper uses command `1` and switches on
`QSEOS_LOAD_SERV_IMAGE_COMMAND`. The translated selector is
`TZ_OS_LOAD_SERVICES_IMAGE_ID`. The reference encoding uses QSEE OS owner 50,
app manager service 1 and command 7. This gives base ID `0x32000107` and
parameter ID `3` (`VAL, VAL, VAL`). For a standard non-atomic SMC64 call the
Android common transport adds convention bit 30, giving `0x72000107`. The
descriptor stores owner, service and command separately. The model stops
before transport encoding.

| Slot | Xiaomi field | Meaning |
| --- | --- | --- |
| 0 | `mdt_len` | Exact length of the complete `.mdt` file in bytes |
| 1 | `img_len` | Unrounded total of the MDT and numbered `.bNN` segments in order |
| 2 | `phy_addr` | Scalar start address of the contiguous image, synthetic in this model |

`tulip_cmnlib_build` requires non-null pointers, a nonzero address and
`0 < mdt_bytes < total_bytes <= allocation_bytes`. Invalid inputs return
`-EINVAL`. The provisional port policy requires the exclusive end
`model_address + total_bytes <= UINT32_MAX`, even for the wide request.
The builder checks this by subtraction and returns `-EOVERFLOW` on violation.
It writes the descriptor only on success and clears all unused argument slots.
Callers must check sizes before narrowing to the typed lengths. Image parsing,
signature checks and address translation are outside the model.

## Completion and ownership

Xiaomi reads `result`, `resp_type` and `data` from return slots 0, 1 and 2.
The service-image success case requires no app ID. A transport error yields
`-EIO`. Failure and unknown results yield `-EINVAL` in the vendor helper.
Incomplete goes through `__qseecom_process_incomplete_cmd`. The outer client
load maps a common-library error to `-EIO`.

`tulip_cmnlib_classify` keeps transport status separate and compares the full
64-bit result. Its conservative ownership policy is specific to this model.

| Transport status | Result | Outcome |
| --- | --- | --- |
| Nonzero | Any | Uncertain |
| Zero | `0` | Complete |
| Zero | `0x00000000ffffffff` | Rejected |
| Zero | `1` incomplete or `2` blocked on listener | Suspended |
| Zero | Anything else, including callback or unknown high bits | Uncertain |

Only complete permits setting the selected library's loaded flag after a new
load. Suspended and uncertain operations require retaining the image until
completion or confirmed teardown. The branch's base QSEE helper serializes
calls and warns on incomplete and blocked replies. It provides no continuation.

## Remaining integration evidence

- Confirm the private Xiaomi definitions, target version and calling convention,
  matching signed images, firmware availability and boot state. Xiaomi initializes
  `commonlib64_loaded` from `qcom,commonlib64-loaded-by-uefi`. A protected apps
  region or `qcom,appsbl-qseecom-support` sets `commonlib_loaded` separately.
  Check the effective device tree and bootloader state for each library.
- Establish contiguous capacity and address visibility to the secure side.
  Xiaomi uses a coherent DMA allocation. The base SCM pool has a shared 256 KiB
  maximum. The proposed 4 MiB staging and 16 MiB reader limits establish no
  allocation guarantee. Verify the actual image sizes and concurrent demand.
- Resolve clock and bus votes, serialized state changes, reentrancy, bounded
  busy handling, listener continuation and teardown before enabling cold loads.
  This model cannot establish safe buffer release on ambiguous completion.

## Sources

- Saved Xiaomi `qseecom.c` at `889ecda6e9bd0ba709ef31521b9715602dbaa9c2`,
  lines 57–64, 467–489, 511–529, 576–578, 654–675, 1163–1176, 2667–2681,
  2794–2816, 4573–4732, 4753–4778, 4874–4983 and 9496–9535. The optional
  comparison pins the saved file's SHA-256 in `check-cmnlib.py`.
- Branch `kernel-base/drivers/firmware/qcom/qcom_scm.c`, lines 93–124,
  331–344, 2097–2167 and 2862–2874. The base defines owner, service and
  result enums. Command 7 comes from the MSM references.
- `ref-msm.h` excerpts the [Redbull private header](https://android.googlesource.com/kernel/msm/+/85b17737b5f2e006eb9bcd2ef70143979a189147/include/soc/qcom/qseecomi.h),
  lines 1–4, 78–84, 140–152, 339, 363, 384, 390–408, 418–419, 447 and 492–498.
  The [Coral header](https://android.googlesource.com/kernel/msm/+/666300e6213607815cf1607e0f33e8e6d22c17a4/include/soc/qcom/qseecomi.h)
  agrees at lines 344, 368 and 497–503. The separate Galaxy Tab S3 reference
  `0188.patch` lines 310–347 also uses command 7.
- `ref-scm.h` excerpts [Android common](https://android.googlesource.com/kernel/common/+/b55aa1a0ae5493883ddbd00dc6c50891819235bb/)
  `drivers/firmware/qcom/qcom_scm.h` lines 1–3, 19–59 and 72. At that revision
  `drivers/firmware/qcom/qcom_scm-smc.c` lines 35–39, 166–181 and 209–223 and
  `include/linux/arm-smccc.h` lines 25–50 describe convention and register handling.
