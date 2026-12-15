"""Disposable storage for the Android 16 SDK guest on QEMU ARM virt."""

from pathlib import Path
import subprocess


MIB = 1 << 20
METADATA_SIZE = 64 * MIB
BLOCK_SIZE = 4096


def create_disks(work: Path) -> list[str]:
    """Append these arguments after virtio-rng and the boot disk on scsi0.

    The caller owns the private temporary directory for the lifetime of QEMU.
    Use androidboot.boot_devices=a003c00.virtio_mmio for this SDK layout.
    Android 16's boot_part_uuid would restrict by-name links to one SCSI disk.
    """
    work = work.absolute()
    if any(p.is_symlink() for p in (work, *work.parents)):
        raise ValueError("Expected a temporary directory without symlinks")

    # ARM virt assigns MMIO transports from high addresses down. This kernel
    # probes in ascending order (run 49553496437, run-qemu.sh --fscrypt saw
    # ext4 first on the command line as vdb and f2fs second as vda).
    disks = [("userdata", 2048 * MIB), ("dummy_b", MIB), ("dummy_a", MIB),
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
    subprocess.run([*mkfs, "-O", features + ",encrypt,stable_inodes,verity,quota,project",
                    "-J", "size=16", "-L", "userdata", "userdata.img"], cwd=work, check=True)

    # Leave one MiB at each end for the primary and backup GPT. An explicit
    # block count bounds mkfs to the partition even with an offset.
    table = f"label: gpt\n\nstart={MIB // 512}, size={METADATA_SIZE // 512}, name=metadata\n"
    subprocess.run(["sfdisk", "--quiet", "metadata.img"], input=table, text=True, cwd=work, check=True)
    subprocess.run([*mkfs, "-O", features, "-L", "metadata", "-E", f"offset={MIB}",
                    "metadata.img", str(METADATA_SIZE // BLOCK_SIZE)], cwd=work, check=True)
    return args
