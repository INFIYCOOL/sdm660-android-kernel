"""Run the image checker on disposable ext4 filesystems without mounting them."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
VENDOR = 'VENDOR/etc/ueventd.rc'
CONTEXTS = 'VENDOR/etc/selinux/vendor_file_contexts'
POLICY = 'VENDOR/etc/selinux/precompiled_sepolicy'
RULE = b'/dev/qseecom 0660 system drmrpc\n'
LABEL = b'/dev/qseecom -c u:object_r:tee_device:s0\n'


class Images(unittest.TestCase):
    def run_case(self, reason, *, changes=None, sparse=False, config=None, policy=False):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            work = Path(tmp)
            tree = work / 'tree'
            header = work / 'ids.h'
            header.write_text('#define AID_SYSTEM 1000\n#define AID_DRMRPC 1026\n')
            files = {VENDOR: RULE, CONTEXTS: LABEL,
                     'SYSTEM/etc/selinux/plat_file_contexts': b'/dev(/.*)? u:object_r:device:s0\n',
                     'VENDOR/build.prop': b'ro.product.vendor.device=tulip\n',
                     'SYSTEM/etc/ueventd.rc': b'import /vendor/etc/ueventd.rc\n'}
            if policy:
                files[POLICY] = b'synthetic placeholder, never a valid policy'
            for name, content in {**files, **(changes or {})}.items():
                if name.startswith('VENDOR/'):
                    dest = tree / name.removeprefix('VENDOR/')
                    dest.parent.mkdir(exist_ok=True, parents=True)
                    dest.write_bytes(content)
            image = work / 'raw.img'
            subprocess.run(['mkfs.ext4', '-q', '-F', '-d', tree, image, '16M'],
                           capture_output=True, check=True)
            if sparse:
                subprocess.run(['img2simg', image, work / 'sparse.img'], check=True)
                image = work / 'sparse.img'
            package = work / 'target-files.zip'
            with ZipFile(package, 'x', compression=ZIP_DEFLATED) as z:
                z.write(image, 'IMAGES/vendor.img')
                for name, data in {**files, **(config or {})}.items():
                    z.writestr(name, data)
            result = subprocess.run([sys.executable, '-IB', HERE / 'check-image.py', package, header,
                                     '--libselinux', os.getenv('LIBSELINUX', 'libselinux.so.1'),
                                     '--checkfc', work / 'absent-checkfc'], capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn(reason, result.stderr)
            self.assertNotIn('checkfc accepted', result.stdout)
            return result.stdout

    def test_real_lookup_without_policy(self):
        self.assertIn('resolves to tee_device', self.run_case('vendor precompiled policy absent'))

    def test_sparse_image_without_tool(self):
        self.assertIn('resolves to tee_device', self.run_case('Android checkfc required', sparse=True, policy=True))

    def test_wrong_owner_same_size(self):
        self.run_case('image content mismatch for /etc/ueventd.rc', changes={VENDOR: RULE.replace(b'0660', b'0666')})

    def test_wrong_label_same_size(self):
        self.run_case('image content mismatch for /etc/selinux/vendor_file_contexts',
                      changes={CONTEXTS: LABEL.replace(b'tee_device', b'bad_device')})

    def test_different_policy(self):
        self.run_case('mismatched image member /etc/selinux/precompiled_sepolicy', policy=True,
                      changes={POLICY: b'other'})

    def test_import_missing(self):
        self.run_case('check Tulip package inputs', config={'SYSTEM/etc/ueventd.rc': b''})

    def test_declared_conflict(self):
        self.run_case('check Tulip package inputs', config={'VENDOR/ueventd.rc': b'/dev/qsee* 0666 root root\n'})

    def test_image_only_legacy_rule(self):
        output = self.run_case('unlisted image member /ueventd.rc',
                               changes={'VENDOR/ueventd.rc': b'/dev/qsee* 0666 root root\n'})
        self.assertNotIn('Vendor image matches', output)

    def test_packaged_only_legacy_rule(self):
        self.run_case('missing image member /ueventd.rc', config={'VENDOR/ueventd.rc': b'# unrelated\n'})

    def test_vendor_device_mismatch(self):
        self.run_case('image content mismatch for /build.prop',
                      changes={'VENDOR/build.prop': b'ro.product.vendor.device=other\n'})

    def test_image_only_device_property(self):
        self.run_case('unlisted image member /etc/build.prop',
                      changes={'VENDOR/etc/build.prop': b'ro.product.vendor.device=other\n'})

    def test_character_device_resolution(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            contexts = Path(tmp) / 'file_contexts'
            contexts.write_bytes(b'/dev(/.*)? u:object_r:device:s0\n' + LABEL.replace(b'-c', b'-b'))
            result = subprocess.run([sys.executable, '-IB', HERE / 'check-image.py', '--lookup',
                                     os.getenv('LIBSELINUX', 'libselinux.so.1'), contexts], capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stderr, b'')


if __name__ == '__main__':
    unittest.main(verbosity=2)
