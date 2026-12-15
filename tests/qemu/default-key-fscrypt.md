# Isolated default-key and fscrypt guest

The F2FS guest enables fs-verity on a separate encrypted file containing
the same 64 KiB public pattern. Before key eviction and after mapper
recreation it requires the encryption and verity flags, an exact SHA-256
measurement, full readback, and `EPERM` on a writable open. The expected
measurement hashes the 256-byte version 1 descriptor with a 4096-byte
block size and no salt. The root is the SHA-256 of the sixteen SHA-256
data-block digests concatenated and zero-padded to one 4096-byte block.
The project 4242 file remains the independent quota and raw XTS sample.

The F2FS case also checks project quota accounting. It requires active
project accounting in VFS v1 format, reads the baseline for synthetic project
4242, then assigns only the newly created encrypted regular file to that ID
with FSGETXATTR/FSSETXATTR. After the write and syncfs, both accounted bytes
and inodes must exceed baseline. Following mapper recreation, remount, key
restoration and full data readback, the file must retain project 4242 and both
usage counters must still exceed baseline. Every recorded hard/soft limit
must retain its baseline value. No quota-on/off, limit-setting or project
inheritance changes are made. The test compares growth rather than assuming
a specific filesystem-dependent byte charge or identical totals across
remount. CI requires the project accounting marker and the overall F2FS PASS.

The same guest also runs the policy/key lifecycle on a separate 128 MiB
F2FS seed after ext4 completes. Both use the synthetic v2 AES-256-XTS/CTS
`IV_INO_LBLK_32` policy, fixed public UUID and distinct public fscrypt and
metadata keys. CI requires `DEFAULT-KEY-F2FS: PASS` and independently checks
all 16 raw F2FS contents units with `--filesystem f2fs`; ext4 keeps its
existing markers and verification.

F2FS uses 4096-byte blocks, 512 blocks per segment and the
recorded Tulip userdata features `encrypt,extra_attr,project_quota,quota,verity,casefold`.
The guest checks both superblocks for `0x1499` through the mapper. It creates
`Å.TXT` in an encrypted casefold directory and reads all 64 KiB via a lowercase
decomposed spelling after key restoration and again after mapper recreation.
The mask alone does not establish quota enforcement or file integrity.
The larger image leaves room
for checkpoint, SIT, NAT, SSA, active logs and GC reserves. `mkfs.f2fs -w 4096`
may retain 512-byte sector fields on regular files; sector size times sectors
per block is still 4096. Its UUID is at offset 108 in each superblock, versus
104 for ext4. No compression, inline file contents or discards are enabled
for this F2FS fixture.

F2FS mounts with `inlinecrypt,background_gc=off,nodiscard,noinline_data`.
After key eviction/restoration and readback, the test syncs, remounts read-only
(checkpointing and stopping GC), and only then captures FIEMAP. It unmounts
before reading the raw backing bytes. This avoids using locations captured
before a possible relocation. F2FS's `MERGED|DATA_ENCRYPTED|ENCODED` flags are
accepted on this path: generic FIEMAP adds ENCODED for DATA_ENCRYPTED. Bare
ENCODED, unwritten, delayed, shared or inline extents fail. This checks
ordinary F2FS encrypted I/O and remount; it does not force or prove GC moves.

Run the manual `bughunt-qemu` workflow with `default_key_only=true`.
`run-default-key.sh` builds the ARM64 kernel in CI, applies the existing
`sdk-fscrypt.patch` and `sdk-default-key.patch` only to that disposable tree,
and boots a guest with no attached disks or network.

The initramfs carries an empty 32 MiB ext4 image with 4096-byte blocks and
the `encrypt` and `stable_inodes` features. The latter is required for
the inode-based IV policy. Virtio RNG supplies guest entropy for fscrypt.
The guest copies every block through dm-default-key
to an unlinked tmpfs file on loop1. It checks the ext4 superblock magic
through the mapper and requires different bytes at the raw backing offset.
The existing two-unit independent AES-XTS known-answer test runs first.

The new test mounts ext4 with `inlinecrypt` and applies a v2 fscrypt policy
using AES-256-XTS contents, AES-256-CTS names and `IV_INO_LBLK_32`. The public
64-byte fscrypt master key differs from the public metadata key. It then:

1. Writes and fsyncs a patterned 64 KiB file and its parent directories.
2. Closes encrypted inode descriptors, removes the fscrypt key, requires
   zero removal flags and `ABSENT` status, and requires keyless filename
   lookup to fail with `ENOKEY` or `ENOENT`.
3. Reinstalls the same key, checks its identifier and `PRESENT` status,
   and compares the full file and exact length.
4. Unmounts ext4, removes the mapper (exercising default-key destruction
   and its key eviction), recreates it with the same metadata key, and mounts
   ext4 again. No image initialization happens on this second mount.
5. Requires the fscrypt key to be absent and keyless lookup to fail again,
   then reinstalls the same key and compares the full file and exact length.
6. Requires successful unmount, mapper removal and loop detachment.

CI requires both `DEFAULT-KEY: PASS` and `DEFAULT-KEY-FSCRYPT: PASS`, power
down, and no failure, BUG, warning, panic or Oops marker. Input hashes bind
the guest sources, runner, patches, ext4 seed, kernel configuration, Image
and initramfs. Artifacts retain logs, configuration and hashes.

The test records the sample inode and block locations with FIEMAP, then
reads the 16 raw blocks after unmount. `verify-default-key-raw.py` derives
the v2 contents and inode hash keys from the public fixture, computes each
block IV and compares all 64 KiB against AES-XTS. It rejects plaintext and
extra encryption by the metadata key. This verifies the software fallback
for this specific ext4 fixture. Handset unlock and Android key services
need separate evidence.
The temporary ext4 seed has no user data; all mounted filesystem writes go
through the encrypted mapping.
