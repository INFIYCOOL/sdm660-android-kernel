# Tulip kernel bf04c97 · Android first-stage test images

[Neutron run 48977410907](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48977410907) builds Linux 7.3.8 with patches 0001 through 0015. This includes the UID table linkage change. Image.gz SHA-256 is `5eee4d44d08780a54f598503d1bbf9d4fafa536fa0982647602a9d099c20c863`. The matching modules.tar SHA-256 is `d51072ee0712f5e2c6ffe104016db41193479842c760cb15ad25bc3bc0b90621`.

Both images use the Shenchao tree, API 36 r02 first-stage init and LP metadata on system. The logical variant expects a logical vendor partition. The mixed variant expects physical ext4 vendor. Partition evidence is insufficient to select one for the handset. Neither candidate was run on a phone. The kernel, panel tree, init, fstab, firmware search path and three module payloads were checked offline. Verify downloads with `sha256sum -c SHA256SUMS` from this directory.

[Current audit and QEMU results](../../../CURRENT_STATUS.md) · [Repacking instructions](../../../docs/TULIP_ANDROID_FIRST_STAGE.md)
