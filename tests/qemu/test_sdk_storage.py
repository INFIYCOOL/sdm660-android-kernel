import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
create_disks = runpy.run_path(str(HERE / "sdk_storage.py"))["create_disks"]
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
        self.assertEqual(vdc.stat().st_size, 2048 * MIB)
        fields = self.check_ext4(vdc, "userdata")
        features = set(fields["Filesystem features"].split())
        self.assertTrue({"encrypt", "stable_inodes", "verity", "quota", "project"} <= features)
        self.assertNotIn("64bit", features)
        for kind in ("User", "Group", "Project"):
            self.assertGreater(int(fields[f"{kind} quota inode"]), 0)

        disk, = scsi
        inspect("sfdisk", "--verify", disk)
        table = json.loads(inspect("sfdisk", "--json", disk))["partitiontable"]
        self.assertEqual((table["label"], table["sectorsize"]), ("gpt", 512))
        part, = table["partitions"]
        self.assertEqual(part["name"], "metadata")
        offset, size = part["start"] * 512, part["size"] * 512
        self.assertEqual((offset, size), (MIB, 64 * MIB))
        metadata = self.work / "partition.ext4"
        with disk.open("rb") as src, metadata.open("xb") as dest:
            src.seek(-512, os.SEEK_END)
            self.assertEqual(src.read(8), b"EFI PART")
            src.seek(offset)
            for _ in range(size // MIB):
                dest.write(src.read(MIB))
        self.assertEqual(metadata.stat().st_size, size)
        self.check_ext4(metadata, "metadata")

    def test_existing_image_is_never_formatted_or_truncated(self):
        existing = self.work / "metadata.img"
        with existing.open("xb") as image:
            image.write(b"keep")
        with self.assertRaises(FileExistsError):
            create_disks(self.work)
        self.assertEqual(existing.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
