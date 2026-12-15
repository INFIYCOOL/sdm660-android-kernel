# SDK init and enforcing coldboot

**The documented failure is a denied property write.** The available inputs
support no change to the SDK boot arguments, kernel audit hooks or SELinux
configuration. This review used branch `8b09088`, the documented SDK run
`48975614594` at `e7b27e7` and saved public sources. The saved configs and
policy sources do not identify the exact kernel and policy in that run.

## Boot path and configuration mismatch

* Exercised `sdk_boot_args()` in `tests/qemu/android_second_stage.py` with
  both Ranchu files present and with neither present. The documented SDK
  takes `androidboot.hardware=ranchu`, `androidboot.fstab_suffix=tulip` and
  `androidboot.super_partition=super`. The runner adds the GPT partition UUID
  and passes these via `-append` alongside PL011 console, panic, log level and
  devkmsg options (lines 153–159 and 299–313). The SDK path discards the phone
  command line. No option here disables SELinux or overrides the LSM list.
* `.github/workflows/bughunt-qemu.yml` lines 146–171 build the SDK kernel from
  `configs/sdm660_android_defconfig` and `configs/debug-qemu.fragment`. The
  defconfig enables `AUDIT`, `SECURITY`, `SECURITYFS`, `SECURITY_NETWORK` and
  `SECURITY_SELINUX` and lists `selinux` in `LSM`. The fragment changes none
  of those. The workflow requires `BOOT_CONFIG=y` and records a digest of the
  final `.config`. The separate `tests/qemu/run-qsee-kernel.sh` lines 21–29
  start from `allnoconfig`. Its `qsee-guest.config` cannot identify SDK options.
* Branch `out-73/sdm660_android_defconfig.built` (7.3.6) and saved
  `out/tulip-738/neutron-ipa/sdm660_android_defconfig.built` (7.3.8) both
  enable audit, syscall audit and SELinux but disable `BOOT_CONFIG`. Neither
  represents the current SDK job. Saved `out/tulip-738/property_service.cpp`
  lines 1390–1425 import `androidboot.*` into `ro.boot.*` separately from
  device tree, command line and bootconfig. The observed Ranchu RC selection
  and successful five mounts agree with the command-line path. The rejected
  `ro.cold_boot_done` is a later socket write, outside that namespace.

## Runtime decision

Source references below are under `out/tulip-738/` except where noted.

1. `ueventd.cpp` lines 293–296 attempt the property write and print elapsed
   time without testing the return. `out/audit-1212/core-init.cpp` lines
   630–633 and 1118–1119 require the value `true` before the wait can finish.
2. `property_service.cpp` lines 279–285, 522–534 and 662–681 distinguish a
   failed peer context lookup, a failed MAC check and a failed value check.
   The documented error matches the MAC branch. `CheckMacPerms` at lines
   169–182 asks libselinux for `property_service set`. The audit callback at
   lines 130–140 and 1407–1410 supplies the property and caller fields.
   The outer PID 1 in the type 1107 userspace AVC is the reporting process.
   The inner `ueventd` context is the coldboot writer. Changing audit delivery
   cannot grant that write.
3. `stringrep.c` lines 84–147 and 234–245 discover the policy class index and
   one-based permission index through selinuxfs. `compute_av.c` lines 30–79
   query `access` and map the returned vector. `selinuxfs.c` lines 789–830
   check the caller's `security compute_av` permission before evaluating the
   requested source and target. `services.c` lines 1192–1248 pass the policy
   class directly to the decision routine. The fourth request field is a
   permission mask. The kernel returns the vector for the whole class, so its
   three-field input parser and libselinux's four-field write are compatible.
   Adding Android userspace classes to `classmap.h` has no support here.
4. Inspected the numbered patches and both compressed stable deltas used by
   `scripts/prepare-kernel.sh`. The 7.3.7 to 7.3.8 SELinux hook change covers
   `MAP_SHARED_VALIDATE` in `selinux_mmap_file`. The 7.3.6 to 7.3.7 netlink
   bind cleanup and Unix socket `recvmsg_inq` inheritance changes do not
   alter the property access decision. No patch in this series changes the
   kernel audit implementation or `security_compute_av_user`.

## Remaining mismatch and decisive check

`docs/TULIP_QEMU_48975614594.txt` documents **both** `init` to `gsid_prop`
and `ueventd` to `cold_boot_done_prop` denied for `property_service set`.
Reference `init.te` lines 699 and 713 provide the access-query macro and
`allow init property_type:property_service set`. Whether `gsid_prop` belongs
to that attribute in the loaded policy remains unknown. The matching SDK
`ueventd` policy, compiled policy, property contexts, guest access vectors
and exact libselinux build were unavailable. The reference rule alone cannot
establish an incorrect kernel decision.

The next discriminating comparison uses the same API 36 r02 disk and kernel
digest. Identify the selected vendor precompile or merged split policy and
compare its effective decisions for both context pairs with the guest's
`property_service` index, `set` bit and returned allowed mask. A denied query
itself differs from a successful query returning a clear bit. If the loaded
policy and guest vector both deny, inspect SDK policy and image pairing. If
they differ, verify class and permission mapping and loaded policy identity.
If the vector allows and libselinux denies, inspect its mapping and cached
decision. No guest progress, policy change or kernel fix is claimed.
