"""Exercise dependency discovery using synthetic ELF files and Android init rules."""
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
helpers = runpy.run_path(str(ROOT / 'scripts/tulip-vendor-services.py'))
inventory = helpers['inventory']


class Inventory(unittest.TestCase):
    def test_ion_provider_by_abi_and_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lib = root / 'lib64'
            lib.mkdir()
            provider = lib / 'libion.so'
            compiler = ['cc', '-shared', '-fPIC', '-nostdlib', '-x', 'c', '-']
            subprocess.run([*compiler, '-o', provider], input=b'int ion_open(void){return 0;}', check=True)
            subprocess.run([*compiler, '-o', lib / 'libQSEEComAPI.so', '-L', lib, '-lion'], check=True,
                           input=b'extern int ion_open(void), ion_close(int); int use(void){return ion_close(ion_open());}')
            row, = inventory(root)['ion_dependencies']
            self.assertEqual((row['status'], row['missing']), ('missing_exports', ['ion_close']))
            subprocess.run([*compiler, '-o', provider], check=True,
                           input=b'int ion_open(void){return 0;} int ion_close(int fd){return fd;}')
            files = inventory(root)['files']
            row, = helpers['ion_dependencies'](files)
            self.assertEqual(row['status'], 'symbol_names_match')
            files['lib64/libion.so']['machine'] += 1
            self.assertEqual(helpers['ion_dependencies'](files)[0]['status'], 'architecture_mismatch')
            files['lib/libQSEEComAPI.so'] = dict(files['lib64/libQSEEComAPI.so'], bits=32)
            row = helpers['ion_dependencies'](files)[0]
            self.assertEqual((row['vendor_candidate'], row['status']), ('lib/libion.so', 'not_in_vendor'))
            provider.unlink()
            self.assertEqual(inventory(root)['ion_dependencies'][0]['status'], 'not_in_vendor')

    def test_tombstone_frames(self):
        files = {'lib64/libQSEEComAPI.so': {'build_id': 'a1bc'}, 'bin/qseecomd': {'build_id': None}}
        lines = ['#00 pc 0001 /vendor/lib64/libQSEEComAPI.so (func+4) (BuildId: A1BC)',
                 'DEBUG: #01 pc dead /system/vendor/lib64/libQSEEComAPI.so (BuildId: a1bc)',
                 '#02 pc 0000 /vendor/lib64/libQSEEComAPI.so (BuildId: 0000)',
                 '#03 pc 0000 /vendor/bin/qseecomd (BuildId: 1234)',
                 '#04 pc 0000 /vendor/lib/libQSEEComAPI.so (BuildId: a1bc)',
                 'unrelated private message']
        rows = helpers['compare_frames'](files, lines)
        self.assertEqual([r['status'] for r in rows], ['match', 'mismatch', 'unknown'])
        self.assertEqual(rows[0]['observed_build_id'], 'a1bc')
        self.assertEqual(helpers['compare_frames'](files, lines[-2:]), [])

    def test_vendor_dependencies(self):
        (ROOT / 'out').mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT / 'out') as tmp:
            root = Path(tmp)
            for directory in ('etc/init/hw', 'bin/hw', 'lib64/hw'):
                (root / directory).mkdir(parents=True)
            (root / 'etc/init/hw/init.target.rc').write_text(
                'service keymaster-3-0 /vendor/bin/hw/fixture --flag\n'
                'service unrelated /vendor/bin/other\n'
                'service vendor.qseecomd /system/vendor/bin/qseecomd\n')
            compiler = ['cc', '-shared', '-fPIC', '-nostdlib', '-x', 'c', '-']
            lib = root / 'lib64/libfixture.so'
            subprocess.run([*compiler, '-Wl,--build-id=0x0102abcd', '-o', lib], check=True,
                           input=b'const char *node(void) {return "/dev/qseecom";}')
            subprocess.run([*compiler, '-o', root / 'bin/hw/fixture', '-L', root / 'lib64',
                            '-lfixture'], check=True,
                           input=b'extern const char *node(void); const char *use(void){return node();}')
            report = inventory(root)
            self.assertEqual(report['missing_vendor_paths'], ['bin/qseecomd'])
            self.assertEqual(report['missing_service_families'], ['gatekeeper'])
            self.assertEqual(len(report['services']), 2)
            info = report['files']['lib64/libfixture.so']
            self.assertEqual(info['device_strings'], ['/dev/qseecom'])
            self.assertEqual(info['bits'], 64)
            self.assertEqual(info['build_id'], '0102abcd')
            impl = root / 'lib64/hw/android.hardware.gatekeeper@1.0-impl-qti.so'
            subprocess.run([*compiler, '-o', impl], check=True, input=b'''
                extern int ion_open(void);
                extern int QSEECom_start_app(void);
                const char *firmware = "keymaster64";
                int init(void) {return ion_open() + QSEECom_start_app();}
            ''')
            (root / 'etc/init/other.rc').write_text('service gatekeeper-1-0 /vendor/bin/hw/fixture\n')
            report = inventory(root)
            self.assertEqual(report['missing_service_families'], [])
            info = report['files'][str(impl.relative_to(root))]
            self.assertEqual(info['interface_imports'], ['QSEECom_start_app', 'ion_open'])
            self.assertEqual(info['firmware_strings'], ['keymaster64'])
            lib.unlink()
            lib.symlink_to('../../outside')
            with self.assertRaisesRegex(ValueError, 'outside vendor tree'):
                inventory(root)


if __name__ == '__main__':
    unittest.main()
