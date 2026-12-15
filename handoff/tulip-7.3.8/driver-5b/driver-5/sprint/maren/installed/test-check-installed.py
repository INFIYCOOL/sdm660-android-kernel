"""Synthetic target-files and unmounted ext4 images. Only checkfc is simulated."""
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
fixtures = runpy.run_path(str(HERE.parent / 'preflight/test-check-preflight.py'))
RULE = 'VENDOR/etc/ueventd.rc'
CONTEXTS = 'VENDOR/etc/selinux/vendor_file_contexts'
PLAT = 'SYSTEM/etc/selinux/plat_file_contexts'
POLICY = 'VENDOR/etc/selinux/precompiled_sepolicy'
IMAGE = 'IMAGES/vendor.img'
LABEL = b'/dev/qseecom -c u:object_r:tee_device:s0\n'
PLATFORM = b'/dev(/.*)? u:object_r:device:s0\n'
SYNTHETIC = b'synthetic checkfc input only'
COMBINED = PLATFORM + b'\n' + LABEL + b'\n'


class Installed(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.build = fixtures['Build'](self.work / 'build', 'fixture')
        self.files = self.build.files
        self.files.update({RULE: b'/dev/qseecom 0660 system drmrpc\n',
                           'SYSTEM/etc/ueventd.rc': b'import /vendor/etc/ueventd.rc\n',
                           PLAT: PLATFORM, CONTEXTS: LABEL, POLICY: SYNTHETIC})
        self.header = self.work / 'aid.h'
        self.header.write_text('#define AID_SYSTEM 1000\n#define AID_DRMRPC 1026\n')
        self.tool = self.work / 'checkfc-test-only'
        self.tool.write_text(f'''#!{sys.executable} -I
from pathlib import Path
import sys
Path(__file__).with_name('called').touch()
print('SYNTHETIC_MARKER', file=sys.stderr)
policy, contexts = map(Path, sys.argv[1:])
sys.exit(0 if policy.read_bytes() == {SYNTHETIC!r} and contexts.read_bytes() == {COMBINED!r} else 1)
''')
        self.tool.chmod(0o700)

    def pack(self, changes=None, sparse=False, hal_mode=0o755):
        tree = self.work / 'tree'
        for member, value in {**self.files, **(changes or {})}.items():
            if member.startswith('VENDOR/') and value is not None:
                path = tree / member.removeprefix('VENDOR/')
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(value)
                if member in (fixtures['hal']['KM'], fixtures['hal']['GK']):
                    path.chmod(hal_mode)
        image = self.work / 'vendor.img'
        subprocess.run(['mkfs.ext4', '-q', '-F', '-d', tree, image, '8M'],
                       cwd=self.work, check=True, capture_output=True)
        if sparse:
            dest = self.work / 'sparse.img'
            subprocess.run(['img2simg', image, dest], cwd=self.work, check=True)
            image = dest
        self.files[IMAGE] = image.read_bytes()
        self.build.pack()

    def verify(self, issue=None, *, called=False, library=None):
        invoked = self.work / 'called'
        invoked.unlink(missing_ok=True)
        build = self.build
        command = [sys.executable, '-I', '-B', HERE / 'check-installed.py', build.zip,
                   build.storage, build.binary, build.index, self.header, '--checkfc', self.tool,
                   '--libselinux', library or os.getenv('LIBSELINUX', 'libselinux.so.1')]
        result = subprocess.run(command, text=True, capture_output=True, timeout=30, cwd=self.work,
                                env={**os.environ, 'TMPDIR': str(self.work)})
        self.assertEqual(result.returncode, int(issue is not None), result.stderr)
        if issue is None:
            self.assertIn('PASS', result.stdout)
            self.assertIn('unverified', result.stdout)
            self.assertEqual(result.stderr, '')
        else:
            self.assertEqual(result.stdout, '')
            self.assertIn(issue, result.stderr)
        self.assertEqual(invoked.exists(), called)
        for marker in ('Traceback', 'SYNTHETIC_MARKER', str(self.work), fixtures['storage']['FINGERPRINT']):
            self.assertNotIn(marker, result.stdout + result.stderr)

    def test_raw_image(self):
        self.pack()
        self.verify(called=True)

    def test_sparse_image(self):
        self.pack(sparse=True)
        self.verify(called=True)

    def test_missing_image_and_policy(self):
        self.build.pack()
        self.verify('missing IMAGES/vendor.img')
        del self.files[POLICY]
        self.pack()
        self.verify('missing vendor precompiled policy')

    def test_index_and_storage_are_mandatory(self):
        self.pack()
        old = self.build.index.read_bytes()
        self.files[fixtures['CMD']] += b' enforcing=0'
        self.build.pack()
        self.build.index.write_bytes(old)
        self.verify('ZIP differs')
        self.build.pin()
        self.verify('boot setting')

    def test_mixed_binary_reference(self):
        self.pack()
        other = fixtures['Build'](self.work / 'other', 'different')
        self.build.binary.write_bytes(other.binary.read_bytes())
        self.build.pin()
        self.verify('SHA-256 mismatch')

    def test_qseecom_and_aid(self):
        self.pack()
        self.header.write_text('#define AID_SYSTEM 1000\n#define AID_DRMRPC 0\n')
        self.verify('platform AID')

    def test_image_only_rule(self):
        self.pack({'VENDOR/ueventd.rc': b'/dev/qsee* 0666 root root\n'})
        self.verify('unlisted image member')

    def test_image_policy_mismatch(self):
        self.pack({POLICY: b'X' * len(SYNTHETIC)})
        self.verify('image content mismatch')

    def test_competing_policy(self):
        self.files['ODM/etc/selinux/precompiled_sepolicy'] = b'other'
        self.pack()
        self.verify('competing ODM')

    def test_missing_tools(self):
        self.pack()
        self.verify('libselinux', library=self.work / 'missing.so')
        self.tool.unlink()
        self.verify('checkfc required')

    def test_policy_tool_rejects(self):
        self.files[POLICY] = b'rejected policy fixture'
        self.pack()
        self.verify('checkfc rejected', called=True)

    def test_image_storage_mismatch(self):
        self.pack({fixtures['VENDOR']: b'SYNTHETIC_MARKER'})
        self.verify('mismatched image member /etc/fstab.tulip', called=True)

    def test_image_executable_mismatch(self):
        path = fixtures['hal']['KM']
        self.pack({path: self.files[path][:-1] + b'X'})
        self.verify('image content mismatch', called=True)

    def test_image_manifest_missing(self):
        self.pack({fixtures['vintf']['FRAGMENT']: None})
        self.verify('vendor init or VINTF member', called=True)

    def test_image_service_mismatch(self):
        self.pack({fixtures['hal']['RC']: b'SYNTHETIC_MARKER'})
        self.verify('vendor init or VINTF member', called=True)

    def test_image_hal_mode(self):
        self.pack(hal_mode=0o644)
        self.verify('execute permission', called=True)

    def test_image_only_odm_policy(self):
        self.pack({'VENDOR/odm/etc/selinux/precompiled_sepolicy': b'other'})
        self.verify('unlisted image member', called=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
