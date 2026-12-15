"""Offline CLI tests with generated target-files, ELF headers and review records."""
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
SCRIPT = HERE / 'check-package.py'
fixtures = runpy.run_path(str(HERE.parent / 'preflight' / 'test-check-preflight.py'))
Build = fixtures['Build']
RAM, VENDOR, INIT, PROP, CMD = (fixtures[key] for key in ('RAM', 'VENDOR', 'INIT', 'PROP', 'CMD'))


class Package(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.build = Build(self.root / 'input files', 'A')
        # Remove the fixture builder's manual stage before every check.
        shutil.rmtree(self.build.stage)
        self.args = [self.build.zip, self.build.storage, self.build.binary, self.build.index]

    def verify(self, error=None, *, script=SCRIPT, args=None, status=None):
        before = set(script.parent.iterdir())
        result = subprocess.run([sys.executable, '-I', '-B', script,
                                 *(self.args if args is None else args)], cwd=self.root,
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, int(error is not None) if status is None else status,
                         result.stderr)
        if error is None:
            self.assertIn('PASS', result.stdout)
            self.assertEqual(result.stderr, '')
        else:
            self.assertEqual(result.stdout, '')
            self.assertIn(error, result.stderr)
        for marker in ('Traceback', 'SYNTHETIC_MARKER', str(self.root), fixtures['storage']['FINGERPRINT']):
            self.assertNotIn(marker, result.stderr + result.stdout)
        self.assertFalse(self.build.stage.exists())
        self.assertEqual(before, set(script.parent.iterdir()))

    def test_automatic_stage_and_unmodified_inputs(self):
        original = [path.read_bytes() for path in self.args]
        self.verify()
        self.assertEqual(original, [path.read_bytes() for path in self.args])

    def test_portable_runtime(self):
        maren = self.root / 'handoff/tulip-7.3.8/driver-5b/driver-5/sprint/maren'
        for relative in ('package/check-package.py', 'preflight/check-preflight.py',
                         'check-services.py', 'check-hal-binaries.py', 'check-retrofit.py', 'check-vintf.py'):
            dest = maren / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(HERE.parent / relative, dest)
        self.verify(script=maren / 'package/check-package.py')

    def test_requires_independent_inputs(self):
        self.verify('Usage', args=self.args[:-1], status=2)
        self.verify('Usage', args=self.build.args, status=2)
        for i in range(4):
            with self.subTest(missing=i):
                args = self.args.copy()
                args[i] = self.root / 'SYNTHETIC_MARKER'
                self.verify('BLOCKED', args=args)

    def test_mixed_inputs_same_fingerprint(self):
        other = Build(self.root / 'second', 'B')
        for i, value in enumerate((other.zip, other.storage, other.binary, other.index)):
            with self.subTest(swapped=i):
                args = self.args.copy()
                args[i] = value
                self.verify('differs from reviewed build', args=args)

    def test_zip_pin_precedes_parsing(self):
        self.build.zip.write_bytes(b'SYNTHETIC_MARKER')
        self.verify('ZIP differs')
        self.build.pin()
        self.verify('BLOCKED')

    def test_each_stage_member_required(self):
        for member in (CMD, RAM, VENDOR, INIT, PROP):
            with self.subTest(member=member):
                data = self.build.files.pop(member)
                self.build.pack()
                self.verify('Tulip vendor device' if member == PROP else 'missing ' + member)
                self.build.files[member] = data

    def test_ambiguous_or_competing_selection(self):
        for path, reason in ((RAM, 'Ambiguous ZIP'), ('VENDOR/etc/fstab.qcom', 'competing'),
                             ('BOOT/bootconfig', 'competing'), ('../SYNTHETIC_MARKER', 'Ambiguous ZIP')):
            with self.subTest(path=path):
                self.build.pack(extra=[(path, b'SYNTHETIC_MARKER')])
                self.verify(reason)

    def test_member_type_and_size(self):
        self.build.pack(modes={RAM: 0o120777})
        self.verify('unsupported or oversized')
        self.build.pack(extra=[('BOOT/RAMDISK', b'elsewhere')], modes={'BOOT/RAMDISK': 0o120777})
        self.verify('ambiguous ZIP parent')
        for data in (b'', b'#' * 262145):
            self.build.files[RAM] = data
            self.build.pack()
            self.verify('unsupported or oversized')

    def test_reindexed_package_still_requires_each_check(self):
        hal = fixtures['hal']
        for member, bad, reason in (
                (CMD, self.build.files[CMD] + b' androidboot.selinux=permissive', 'boot setting'),
                (RAM, self.build.files[RAM].replace(b'quota', b'quota,formattable'), 'formattable'),
                (VENDOR, self.build.files[VENDOR].replace(b'+emmc_optimized', b''), 'incompatible /data'),
                (INIT, self.build.files[INIT].replace(b'--late', b'--early'), 'early/late'),
                (PROP, self.build.files[PROP].replace(b'/123:', b'/456:'), 'fingerprint'),
                (hal['RC'], hal['INIT'].replace('user system', 'user root').encode(), 'system UID'),
                (hal['GK'], b'SYNTHETIC_MARKER', 'SHA-256 mismatch'),
                (fixtures['vintf']['FRAGMENT'], b'<manifest type="device"/>', 'gatekeeper missing')):
            with self.subTest(member=member):
                old = self.build.files[member]
                self.build.files[member] = bad
                self.build.pack()
                self.verify(reason)
                self.build.files[member] = old

    def test_independent_encryption_evidence_required(self):
        path = self.build.storage
        path.write_bytes(path.read_bytes().replace(b'absent', b'unknown'))
        self.build.pin()
        self.verify('metadata_encryption')

    def test_reindexed_mixed_references(self):
        other = Build(self.root / 'other', 'B')
        for path, wrong, reason in ((self.build.storage, other.storage, 'fstab_sha256'),
                                    (self.build.binary, other.binary, 'SHA-256 mismatch')):
            old = path.read_bytes()
            path.write_bytes(wrong.read_bytes())
            self.build.pin()
            self.verify(reason)
            path.write_bytes(old)


if __name__ == '__main__':
    unittest.main(verbosity=2)
