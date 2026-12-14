"""Synthetic target-files tests for the merged security HAL declarations."""
from io import BytesIO
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
import warnings
from zipfile import ZipFile, ZipInfo

SCRIPT = Path(__file__).resolve().with_name('check-vintf.py')
module = runpy.run_path(str(SCRIPT))
check, Blocked = module['check'], module['Blocked']
PROP = 'VENDOR/build.prop'
VENDOR = 'VENDOR/etc/vintf/manifest.xml'
ODM = 'ODM/etc/vintf/manifest.xml'
FRAGMENT = 'VENDOR/etc/vintf/manifest/gatekeeper.xml'
BASE = '''<manifest version="1.0" type="device">
<hal format="hidl"><name>android.hardware.keymaster</name><transport>hwbinder</transport>
<version>3.0</version><interface><name>IKeymasterDevice</name><instance>default</instance></interface></hal>
</manifest>'''
GK = '''<manifest version="1.0" type="device"><hal format="hidl">
<name>android.hardware.gatekeeper</name><transport>hwbinder</transport>
<fqname>@1.0::IGatekeeper/default</fqname></hal></manifest>'''


def archive(files):
    stream = BytesIO()
    with ZipFile(stream, 'w') as zipfile, warnings.catch_warnings():
        warnings.filterwarnings('ignore', 'Duplicate name:')
        for name, value in files:
            zipfile.writestr(name, value)
    return stream


def verify(changes=None, extras=()):
    files = {PROP: 'ro.product.vendor.device=tulip', VENDOR: BASE, ODM: GK, **(changes or {})}
    entries = [(key, value) for key, value in files.items() if value is not None]
    with ZipFile(archive([*entries, *extras])) as package:
        return check(package)


class Vintf(unittest.TestCase):

    def test_exact_hidl_hal_pair(self):
        self.assertEqual(verify(), {'android.hardware.keymaster', 'android.hardware.gatekeeper'})

    def test_merged_vendor(self):
        combined = BASE.replace('</manifest>', GK[GK.index('<hal '):])
        self.assertEqual(verify({VENDOR: combined, ODM: None}), verify())

    def test_selected_xml_cli(self):
        with tempfile.TemporaryDirectory(dir=SCRIPT.parent) as tmp:
            xml = Path(tmp) / 'manifest.xml'
            xml.write_text(BASE.replace('</manifest>', GK[GK.index('<hal '):]))
            command = [sys.executable, '-IB', SCRIPT, '--merged', xml]
            output = subprocess.run(command, capture_output=True, text=True, check=True)
            self.assertIn('identity are unverified', output.stdout)
            xml.write_text(BASE)
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn('gatekeeper missing', result.stderr)

    def test_zip_cli(self):
        with tempfile.TemporaryDirectory(dir=SCRIPT.parent) as tmp:
            path = Path(tmp) / 'target-files.zip'
            path.write_bytes(archive([(PROP, 'ro.product.vendor.device=tulip'), (VENDOR, BASE),
                                      (FRAGMENT, GK)]).getvalue())
            command = [sys.executable, '-IB', SCRIPT, path]
            output = subprocess.run(command, capture_output=True, text=True, check=True)
            self.assertIn('Gatekeeper 1.0', output.stdout)
            self.assertNotIn('Single XML', output.stdout)

    def test_fragment_locations(self):
        for partition in ('VENDOR', 'ODM', 'VENDOR/odm'):
            with self.subTest(partition=partition):
                fragment = FRAGMENT.replace('VENDOR', partition)
                self.assertEqual(verify({ODM: None, fragment: GK}), verify())

    def test_absent_gatekeeper(self):
        with self.assertRaisesRegex(Blocked, 'gatekeeper missing'):
            verify({ODM: None, 'SYSTEM/etc/vintf/manifest.xml': GK})

    def test_missing_base(self):
        with self.assertRaisesRegex(Blocked, 'base manifest'):
            verify({VENDOR: None, FRAGMENT: BASE})

    def test_duplicate_security_hal(self):
        with self.assertRaisesRegex(Blocked, 'gatekeeper duplicate'):
            verify({FRAGMENT: GK})
        with self.assertRaisesRegex(Blocked, 'ambiguous version'):
            verify({ODM: GK.replace('</hal>', '<fqname>@1.0::IGatekeeper/default</fqname></hal>')})

    def test_wrong_device_or_version(self):
        with self.assertRaisesRegex(Blocked, 'Tulip'):
            verify({PROP: 'ro.product.vendor.device=whyred'})
        with self.assertRaisesRegex(Blocked, 'android.hardware.keymaster'):
            verify({VENDOR: BASE.replace('3.0', '4.0')})

    def test_wrong_transport_or_instance(self):
        for old, new in [('hidl', 'aidl'), ('hwbinder', 'passthrough'), ('default', 'secondary'),
                         ('IGatekeeper', 'IKeymasterDevice'), ('@1.0', '@1.1')]:
            with self.subTest(old=old), self.assertRaisesRegex(Blocked, 'gatekeeper'):
                verify({ODM: GK.replace(old, new)})

    def test_unresolved_selection(self):
        with self.assertRaisesRegex(Blocked, 'override'):
            verify({ODM: GK.replace('<hal ', '<hal override="true" ')})
        for member in ('VENDOR/manifest.xml', 'ODM/etc/vintf/manifest_sku.xml'):
            with self.subTest(member=member), self.assertRaisesRegex(Blocked, 'libvintf'):
                verify({member: GK})

    def test_unreadable_xml(self):
        for data in ('<manifest>', '<!DOCTYPE manifest>' + GK, GK.replace('device', 'framework')):
            with self.assertRaises(Blocked):
                verify({ODM: data})

    def test_ambiguous_package(self):
        with self.assertRaisesRegex(Blocked, 'ambiguous ZIP'):
            verify(extras=[(VENDOR, BASE)])
        with self.assertRaisesRegex(Blocked, 'ambiguous ZIP'):
            verify({'ODM/etc/vintf/../vintf/manifest.xml': GK})
        link = ZipInfo(FRAGMENT)
        link.external_attr = 0o120777 << 16
        with self.assertRaisesRegex(Blocked, 'linked'):
            verify(extras=[(link, 'placeholder')])

    def test_nonsecurity_hal_ignored(self):
        audio = '<hal format="hidl"><name>android.hardware.audio</name></hal>'
        self.assertEqual(verify({VENDOR: BASE.replace('</manifest>', audio + '</manifest>')}), verify())


if __name__ == '__main__':
    unittest.main(verbosity=2)
