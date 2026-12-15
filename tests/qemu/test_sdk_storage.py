import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import hashlib


HERE = Path(__file__).resolve().parent
storage = runpy.run_path(str(HERE / "sdk_storage.py"))
create_disks = storage["create_disks"]
MIB = 1 << 20


def inspect(*args):
    return subprocess.run(args, env={**os.environ, "LC_ALL": "C"}, text=True,
                          capture_output=True, check=True).stdout


class SDKStorage(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(dir=HERE, prefix="storage, test ")
        self.addCleanup(scratch.cleanup)
        self.work = Path(scratch.name)

    def check_ext4(self, image, label):
        inspect("e2fsck", "-fn", image)
        header = inspect("dumpe2fs", "-h", image)
        fields = dict(line.split(":", 1) for line in header.splitlines() if ":" in line)
        self.assertEqual(fields["Filesystem volume name"].strip(), label)
        self.assertEqual(int(fields["Block size"]), 4096)
        self.assertEqual(int(fields["Block count"]) * 4096, image.stat().st_size)
        listing = inspect("debugfs", "-R", "ls -p /", image)
        names = [row.split("/")[5] for row in listing.splitlines() if row.startswith("/")]
        self.assertCountEqual(names, [".", "..", "lost+found"])
        return fields

    def test_guest_devices_and_fresh_filesystems(self):
        args = create_disks(self.work)
        self.assertEqual(len(args), 16)
        virtio = []
        scsi = []
        for i in range(0, len(args), 4):
            drive_flag, drive, device_flag, device = args[i:i + 4]
            self.assertEqual((drive_flag, device_flag), ("-drive", "-device"))
            options, drive_id = drive.rsplit(",id=", 1)
            path = self.work / (drive_id + ".img")
            self.assertTrue(path.is_file() and not path.is_symlink())
            self.assertEqual(options, f"file={str(path).replace(',', ',,')},format=raw,if=none")
            if device == f"virtio-blk-device,drive={drive_id}":
                virtio.append(path)
            else:
                self.assertEqual(device, f"scsi-hd,bus=scsi0.0,scsi-id=1,lun=0,drive={drive_id}")
                scsi.append(path)

        vda, vdb, vdc = reversed(virtio)
        self.assertNotEqual(vda, vdb)
        for dummy in (vda, vdb):
            self.assertEqual(dummy.stat().st_size, MIB)
            self.assertEqual(dummy.read_bytes(), bytes(MIB))
        self.assertEqual(storage['BOOT_DEVICES'], 'a003c00.virtio_mmio,a003a00.virtio_mmio')
        fields = self.check_partition(vdc, 'userdata', 2048 * MIB)
        features = set(fields["Filesystem features"].split())
        self.assertTrue({"encrypt", "stable_inodes", "verity", "quota", "project"} <= features)
        self.assertNotIn("64bit", features)
        for kind in ("User", "Group", "Project"):
            self.assertGreater(int(fields[f"{kind} quota inode"]), 0)

        disk, = scsi
        self.check_partition(disk, 'metadata', 64 * MIB)

    def check_partition(self, disk, label, expected_size):
        self.assertEqual(disk.stat().st_size, expected_size + 2 * MIB)
        inspect("sfdisk", "--verify", disk)
        table = json.loads(inspect("sfdisk", "--json", disk))["partitiontable"]
        self.assertEqual((table["label"], table["sectorsize"]), ("gpt", 512))
        part, = table["partitions"]
        self.assertEqual(part["name"], label)
        offset, size = part["start"] * 512, part["size"] * 512
        self.assertEqual((offset, size), (MIB, expected_size))
        image = self.work / (label + '.ext4')
        with disk.open("rb") as src, image.open("xb") as dest:
            src.seek(-512, os.SEEK_END)
            self.assertEqual(src.read(8), b"EFI PART")
            src.seek(offset)
            zeros = bytes(MIB)
            for _ in range(size // MIB):
                chunk = src.read(MIB)
                self.assertEqual(len(chunk), MIB)
                if chunk == zeros:
                    dest.seek(MIB, os.SEEK_CUR)
                else:
                    dest.write(chunk)
            dest.truncate(size)
        return self.check_ext4(image, label)

    def test_overlay_moves_only_userdata_path_and_label(self):
        image = self.work / 'source.img'
        overlay = self.work / 'guest.qcow2'
        offset, length = MIB, 97169408
        fstab = b'/dev/block/vdc   /data     ext4 noatime wait,quota,fileencryption=aes-256-xts:aes-256-cts\n'
        label = b'/dev/block/vdc               u:object_r:userdata_block_device:s0\n'
        with image.open('xb') as stream:
            stream.seek(offset)
            stream.write(fstab + label)
            stream.truncate(offset + length)
        inspect('qemu-img', 'create', '-q', '-f', 'qcow2', '-F', 'raw', '-b', image, overlay)
        edit = storage['partition_paths']
        with self.assertRaises(ValueError):
            edit(image, (offset, length), overlay)
        with image.open('rb') as stream:
            stream.seek(offset)
            digest = hashlib.sha256(stream.read()).hexdigest()
        with patch.dict(edit.__globals__, VENDOR_SHA256=digest):
            edit(image, (offset, length), overlay)
        result = self.work / 'readback.img'
        inspect('qemu-img', 'convert', '-f', 'qcow2', '-O', 'raw', overlay, result)
        with image.open('rb') as src, result.open('rb') as dst:
            self.assertEqual(src.read(offset), dst.read(offset))
            self.assertEqual(src.read(len(fstab + label)), fstab + label)
            self.assertEqual(dst.read(len(fstab + label)), (fstab + label).replace(b'vdc ', b'vdc1'))
            for _ in range(0, length, MIB):
                self.assertEqual(src.read(MIB), dst.read(MIB))

    def test_existing_image_is_never_formatted_or_truncated(self):
        existing = self.work / "metadata.img"
        with existing.open("xb") as image:
            image.write(b"keep")
        with self.assertRaises(FileExistsError):
            create_disks(self.work)
        self.assertEqual(existing.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
