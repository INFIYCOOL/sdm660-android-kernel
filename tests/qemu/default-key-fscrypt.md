# Isolated default-key and fscrypt guest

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
