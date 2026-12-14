"""Synthetic same-build and mixed-build tests for the offline wrapper."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
import warnings
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED


HERE = Path(__file__).resolve().parent
SCRIPT = HERE / 'check-preflight.py'
main = runpy.run_path(str(SCRIPT))['main']
storage = runpy.run_path(str(HERE.parent / 'test-check-retrofit.py'))
hal = runpy.run_path(str(HERE.parent / 'test-check-hal-binaries.py'))
vintf = runpy.run_path(str(HERE.parent / 'test-check-vintf.py'))
RAM = 'BOOT/RAMDISK/fstab.tulip'
VENDOR = 'VENDOR/etc/fstab.tulip'
INIT = 'VENDOR/etc/init/hw/init.tulip.rc'
PROP = 'VENDOR/build.prop'
CMD = 'BOOT/cmdline'
MAPPING = {RAM: 'root/fstab.tulip', VENDOR: 'vendor/etc/fstab.tulip',
           INIT: 'vendor/etc/init/hw/init.tulip.rc', PROP: 'vendor/build.prop', CMD: 'cmdline'}


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Build:
    def __init__(self, folder, tag, fingerprint=storage['FINGERPRINT']):
        self.stage = folder / 'stage'
        self.zip = folder / 'target-files.zip'
        self.storage = folder / 'storage.json'
        self.binary = folder / 'binary.json'
        self.index = folder / 'review.json'
        self.args = [self.zip, self.stage, self.storage, self.binary, self.index]
        suffix = ('# build ' + tag + '\n').encode()
        fstab = storage['FSTAB'].encode() + suffix
        init = storage['RC'].encode() + suffix
        km = hal['elf'](64) + suffix
        gk = hal['elf'](32) + suffix
        self.files = {
            CMD: storage['COMMAND'].encode(), RAM: fstab, VENDOR: fstab, INIT: init,
            PROP: ('ro.product.vendor.device=tulip\nro.vendor.build.fingerprint=' + fingerprint + '\n').encode(),
            hal['KM']: km, hal['GK']: gk, hal['RC']: hal['INIT'].encode(),
            vintf['VENDOR']: vintf['BASE'].encode(), vintf['FRAGMENT']: vintf['GK'].encode(),
        }
        for member, path in MAPPING.items():
            dest = self.stage / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(self.files[member])
        self.storage.write_text(json.dumps(dict(vendor_fingerprint=fingerprint,
            fstab_sha256=digest(fstab), init_sha256=digest(init), fileencryption=storage['POLICY'],
            metadata_encryption='absent', keydirectory='absent')))
        self.binary.write_text(json.dumps({'vendor_fingerprint': fingerprint,
            'keymaster-3-0': {'abi': 'arm64', 'sha256': digest(km)},
            'gatekeeper-1-0': {'abi': 'arm', 'sha256': digest(gk)}}))
        self.pack()

    def pin(self):
        self.index.write_text(json.dumps({'target_files_sha256': digest(self.zip.read_bytes()),
                                          'storage_sha256': digest(self.storage.read_bytes()),
                                          'binaries_sha256': digest(self.binary.read_bytes())}))

    def pack(self, extra=(), modes=None):
        with ZipFile(self.zip, 'w') as archive, warnings.catch_warnings():
            warnings.filterwarnings('ignore', 'Duplicate name:')
            for name, data in [*self.files.items(), *extra]:
                entry = ZipInfo(name)
                entry.create_system = 3
                mode = 0o100755 if name in (hal['KM'], hal['GK']) else 0o100644
                entry.external_attr = (modes or {}).get(name, mode) << 16
                archive.writestr(entry, data, compress_type=ZIP_DEFLATED)
        self.pin()


class Preflight(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.a = Build(self.root / 'a', 'A')

    def verify(self, error=None, args=None):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(args or self.a.args)
        self.assertEqual(status, int(error is not None), err.getvalue())
        if error is None:
            self.assertIn('PASS', out.getvalue())
            self.assertEqual(err.getvalue(), '')
        else:
            self.assertEqual(out.getvalue(), '')
            self.assertIn(error, err.getvalue())
        for marker in (storage['FINGERPRINT'], 'SYNTHETIC_MARKER', str(self.root)):
            self.assertNotIn(marker, out.getvalue() + err.getvalue())

    def test_cli(self):
        for args, expected in ((self.a.args, 0), (self.a.args[:-1], 2),
                               (self.a.args[:-1] + [self.root / 'missing'], 1)):
            result = subprocess.run([sys.executable, '-I', '-B', SCRIPT, *args],
                                    text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, expected, result.stderr)
            self.assertEqual('PASS' in result.stdout, expected == 0)
            self.assertNotIn('Traceback', result.stderr)

    def test_two_valid_builds_same_fingerprint(self):
        b = Build(self.root / 'b', 'B')
        self.verify()
        self.verify(args=b.args)
        for i, error in enumerate(('ZIP differs', 'stage differs', 'storage record',
                                   'binaries record', 'record differs')):
            with self.subTest(swapped=i):
                args = self.a.args.copy()
                args[i] = b.args[i]
                self.verify(error, args)
        # Valid standalone storage for A and valid HALs for B cannot pass together,
        # even if the index is mistakenly regenerated over those inputs.
        b.storage.write_bytes(self.a.storage.read_bytes())
        b.pin()
        self.verify('stage differs', [b.zip, self.a.stage, b.storage, b.binary, b.index])
        self.verify('fstab_sha256', b.args)

    def test_different_reference_fingerprints(self):
        other = Build(self.root / 'other', 'A', storage['FINGERPRINT'].replace('123', '456'))
        self.verify(args=other.args)
        for path, other_path in ((self.a.binary, other.binary), (self.a.storage, other.storage)):
            original = path.read_bytes()
            path.write_bytes(other_path.read_bytes())
            self.a.pin()
            self.verify('fingerprint')
            path.write_bytes(original)

    def test_all_staged_bytes_bound(self):
        for member, relative in MAPPING.items():
            with self.subTest(member=member):
                path = self.a.stage / relative
                original = path.read_bytes()
                path.write_bytes(original + b'\n')
                self.verify('stage differs from ' + member)
                path.write_bytes(original)

    def test_missing_members(self):
        for member in MAPPING:
            with self.subTest(member=member):
                value = self.a.files.pop(member)
                self.a.pack()
                self.verify('Tulip vendor device' if member == PROP else 'missing ' + member)
                self.a.files[member] = value

    def test_each_checker_blocks_independently(self):
        for name, value, error in (
                (hal['RC'], hal['INIT'].replace('user system', 'user root').encode(), 'system UID'),
                (hal['KM'], b'SYNTHETIC_MARKER', 'SHA-256 mismatch'),
                (vintf['FRAGMENT'], b'<manifest type="device"/>', 'gatekeeper missing'),
                (CMD, self.a.files[CMD] + b' enforcing=0', 'boot setting')):
            with self.subTest(name=name):
                old = self.a.files[name]
                self.a.files[name] = value
                if name in MAPPING:
                    (self.a.stage / MAPPING[name]).write_bytes(value)
                self.a.pack()
                self.verify(error)
                self.a.files[name] = old

    def test_encryption_unknown(self):
        self.a.storage.write_text(self.a.storage.read_text().replace('absent', 'unknown'))
        self.a.pin()
        self.verify('metadata_encryption')

    def test_zip_only_selection(self):
        for name in ('VENDOR/etc/fstab.qcom', 'ODM/etc/fstab.tulip', 'BOOT/bootconfig',
                     'VENDOR_BOOT/RAMDISK/fstab.tulip', 'ROOT/fstab.tulip', 'VENDOR/etc/build.prop'):
            with self.subTest(name=name):
                self.a.pack(extra=[(name, b'# SYNTHETIC_MARKER')])
                self.verify('competing')

    def test_stage_only_selection(self):
        (self.a.stage / 'root/fstab.qcom').write_bytes(b'# other')
        self.verify('competing')

    def test_zip_membership(self):
        self.a.pack(extra=[(RAM, self.a.files[RAM])])
        self.verify('Ambiguous ZIP')
        self.a.pack(extra=[('BOOT/RAMDISK/../other', b'')])
        self.verify('Ambiguous ZIP')
        self.a.pack(extra=[('BOOT/RAMDISK', b'other')], modes={'BOOT/RAMDISK': 0o120777})
        self.verify('ambiguous ZIP parent')
        self.a.pack(modes={RAM: 0o120777})
        self.verify('unsupported or oversized')
        self.a.files[RAM] = b'A' * 262145
        self.a.pack()
        self.verify('oversized')

    def test_stage_symlink_and_missing(self):
        ram = self.a.stage / MAPPING[RAM]
        ram.unlink()
        self.verify('missing')
        ram.symlink_to(self.a.stage / MAPPING[VENDOR])
        self.verify('regular file')

    def test_index_format(self):
        text = self.a.index.read_text()
        for bad in ('{', '[]', '{}', text.replace('binaries_sha256', 'other'),
                    text.replace(digest(self.a.zip.read_bytes()), 'SYNTHETIC_MARKER'),
                    '{"storage_sha256":"other",' + text[1:]):
            self.a.index.write_text(bad)
            self.verify('BLOCKED')

    def test_reviewed_reference_schemas(self):
        for path in (self.a.storage, self.a.binary):
            original = path.read_bytes()
            path.write_bytes(b'{"vendor_fingerprint":"other",' + original[1:])
            self.a.pin()
            self.verify('duplicate')
            path.write_bytes(original)

    def test_zip_change_outside_checked_members(self):
        index = self.a.index.read_bytes()
        self.a.pack(extra=[('META/other.txt', b'different')])
        self.a.index.write_bytes(index)
        self.verify('ZIP differs')

    def test_invalid_zip(self):
        self.a.zip.write_bytes(b'SYNTHETIC_MARKER')
        self.a.pin()
        self.verify('unreadable')


if __name__ == '__main__':
    unittest.main(verbosity=2)
