"""Disposable storage for the Android 16 SDK guest on QEMU ARM virt."""

import hashlib
from pathlib import Path
import subprocess


MIB = 1 << 20
METADATA_SIZE = 64 * MIB
USERDATA_SIZE = 2048 * MIB
BLOCK_SIZE = 4096
BOOT_DEVICES = 'a003c00.virtio_mmio,a003a00.virtio_mmio'
VENDOR_SHA256 = '1a0ce9776de986ed066446df5bb4215b6d71f112e5dd28ce8c8593a06a6a13a9'


def partition_paths(image, vendor, overlay):
    """Move the pinned SDK's fstab and userdata label together in guest.qcow2."""
    offset, length = vendor
    if length != 97169408 or offset < 0:
        raise ValueError('Unexpected API 36 r02 vendor extent')
    with image.open('rb') as stream:
        stream.seek(offset)
        data = stream.read(length)
    if hashlib.sha256(data).hexdigest() != VENDOR_SHA256:
        raise ValueError('SDK partition layout requires the pinned Ranchu vendor image')
    # Both files have spare whitespace after vdc. Consume one space each,
    # retaining inode sizes, extents, xattrs, encryption options and policy.
    prefix = b'/dev/block/vdc'
    edits = []
    for suffix in (b'   /data     ext4 ', b'               u:object_r:userdata_block_device:s0\n'):
        if data.count(prefix + suffix) != 1:
            raise ValueError('Unexpected SDK userdata path or file context')
        edits.append(offset + data.index(prefix + suffix) + len(prefix))
    for pos in edits:
        subprocess.run(['qemu-io', '-f', 'qcow2', '-c', f'write -P 49 {pos} 1', overlay], check=True)
        subprocess.run(['qemu-io', '-f', 'qcow2', '-c', f'read -P 49 {pos} 1', overlay], check=True)
    print('SDK overlay: Ranchu fstab and userdata_block_device moved to /dev/block/vdc1', flush=True)


def create_disks(work: Path) -> list[str]:
    """Append these arguments after virtio-rng and the boot disk on scsi0.

    The caller owns the private temporary directory for the lifetime of QEMU.
    BOOT_DEVICES selects the SCSI controller and the userdata MMIO transport.
    Android 16's boot_part_uuid would restrict by-name links to one disk.
    """
    work = work.absolute()
    if any(p.is_symlink() for p in (work, *work.parents)):
        raise ValueError("Expected a temporary directory without symlinks")

    # ARM virt assigns MMIO transports from high addresses down. This kernel
    # probes in ascending order (run 49553496437, run-qemu.sh --fscrypt saw
    # ext4 first on the command line as vdb and f2fs second as vda).
    disks = [("userdata", USERDATA_SIZE + 2 * MIB), ("dummy_b", MIB), ("dummy_a", MIB),
             ("metadata", METADATA_SIZE + 2 * MIB)]
    args = []
    for name, size in disks:
        path = work / f"{name}.img"
        with path.open("xb") as image:
            image.truncate(size)
        device = ("scsi-hd,bus=scsi0.0,scsi-id=1,lun=0" if name == "metadata"
                  else "virtio-blk-device")
        args += ["-drive", f"file={str(path).replace(',', ',,')},format=raw,if=none,id={name}",
                 "-device", f"{device},drive={name}"]

    # Keep 32-byte group descriptors for Android's in-place encryption pass.
    # Guest vold creates the keys and encrypts the fresh filesystem.
    mkfs = ["mkfs.ext4", "-q", "-F", "-b", str(BLOCK_SIZE), "-m", "0"]
    features = "^64bit,^metadata_csum_seed,^orphan_file"
    # Android's mount handler needs /sys/block/vdc/vdc1 to find the root disk.
    # Leave one MiB at each end and keep mkfs inside the partition.
    for label, size in (("userdata", USERDATA_SIZE), ("metadata", METADATA_SIZE)):
        filename = label + '.img'
        table = f"label: gpt\n\nstart={MIB // 512}, size={size // 512}, name={label}\n"
        subprocess.run(["sfdisk", "--quiet", filename], input=table, text=True, cwd=work, check=True)
        options = ["-O", features]
        if label == 'userdata':
            options = ["-O", features + ",encrypt,stable_inodes,verity,quota,project", "-J", "size=16"]
        subprocess.run([*mkfs, *options, "-L", label, "-E", f"offset={MIB}",
                        filename, str(size // BLOCK_SIZE)], cwd=work, check=True)
    return args
