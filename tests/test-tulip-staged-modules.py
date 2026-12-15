"""Synthetic ARM64 .modinfo, Android staging and prebuilt ZIP regressions."""
import hashlib
from io import BytesIO
from pathlib import Path
import runpy
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
import warnings
from zipfile import ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/check-tulip-staged-modules.py'
CHECK = runpy.run_path(str(SCRIPT))
DEVICE = CHECK['DEVICE']
BASE = CHECK['PREFIX'] + 'modules/'
VENDOR = 'VENDOR/lib/modules/'
EARLY = 'BOOT/RAMDISK/lib/modules/'
INIT = 'VENDOR/etc/init/init.modules.rc'
ALL = (DEVICE / 'modules.all').read_text().split()
FIRST = (DEVICE / 'modules.early').read_text().split()
ALIAS = b'alias platform:rng qcom_rng\n'


def module(driver, depends='', extra=b''):
    name = driver.replace('-', '_').encode()
    info = (b'name=' + name + b'\0depends=' + depends.encode() + b'\0vermagic='
            b'7.3.8-sdm660+ SMP preempt mod_unload modversions aarch64\0' + extra)
    strings = b'\0.shstrtab\0.modinfo\0'
    header = bytearray(64)
    header[:7] = b'\x7fELF\x02\x01\x01'
    struct.pack_into('<HHI', header, 16, 1, 183, 1)
    struct.pack_into('<Q', header, 40, 64)
    struct.pack_into('<6H', header, 52, 64, 0, 0, 64, 3, 1)
    sections = (bytes(64) + struct.pack('<II16xQQ24x', 1, 3, 256, len(strings))
                + struct.pack('<II16xQQ24x', 11, 1, 256 + len(strings), len(info)))
    # Structural placeholder only. No key or cryptographic signature is used.
    trailer = b'fixture' + struct.pack('>BBBx4xI', 0, 0, 2, 7) + b'~Module signature appended~\n'
    return bytes(header) + sections + strings + info + trailer


def archive(files, extra=()):
    stream = BytesIO()
    with ZipFile(stream, 'w') as out, warnings.catch_warnings():
        warnings.filterwarnings('ignore', 'Duplicate name:')
        for name, data in [*files.items(), *extra]:
            if data is not None:
                out.writestr(name, data)
    return stream.getvalue()


def manifest(files):
    return b''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n'.encode()
                    for name, data in files.items() if name != 'SHA256SUMS' and data is not None)


class StagedModules(unittest.TestCase):
    def setUp(self):
        self.prebuilt = {BASE + n + '.ko': module(n) for n in ALL}
        self.prebuilt[BASE + 'qcom-rng.ko'] = module('qcom-rng', 'rng_core', b'alias=platform:rng\0')
        self.prebuilt[BASE + 'rmtfs_mem.ko'] = module('rmtfs_mem', 'qcom-rng')
        self.prebuilt.update({CHECK['PREFIX'] + s: b'fixture ' + s.encode() for s in
                              ('Image.gz', 'sdm636-xiaomi-tulip.dtb', 'sdm636-xiaomi-tulip-shenchao.dtb')})
        self.prebuilt['build-info/sdm660_android_defconfig.built'] = b'fixture config'
        self.prebuilt['SHA256SUMS'] = manifest(self.prebuilt)
        self.target = {INIT: (DEVICE / 'init.modules.rc').read_bytes(), 'SYSTEM/build.prop': b'other'}
        for root, names, prefix in [(VENDOR, ALL, '/vendor/lib/modules/'), (EARLY, FIRST, '/lib/modules/')]:
            self.target.update({root + n + '.ko': self.prebuilt[BASE + n + '.ko'] for n in names})
            self.target[root + 'modules.load'] = ''.join(n + '.ko\n' for n in names).encode()
            edges = {'qcom-rng': ['rng-core'], 'rmtfs_mem': ['qcom-rng', 'rng-core']}
            self.target[root + 'modules.dep'] = ''.join(
                prefix + n + '.ko:' + ''.join(' ' + prefix + d + '.ko' for d in edges.get(n, [])) + '\n'
                for n in names).encode()
            self.target[root + 'modules.alias'] = b'# depmod\n' + ALIAS
            self.target[root + 'modules.softdep'] = b''

    def check(self, error=None, *, target=None, prebuilt=None, extra=(), pre_extra=(), rehash=False):
        files = {**self.prebuilt, **(prebuilt or {})}
        if rehash:
            files['SHA256SUMS'] = manifest(files)
        with ZipFile(BytesIO(archive({**self.target, **(target or {})}, extra))) as product, \
                ZipFile(BytesIO(archive(files, pre_extra))) as inputs:
            if error:
                with self.assertRaisesRegex(ValueError, error):
                    CHECK['verify'](product, inputs)
            else:
                self.assertEqual(CHECK['verify'](product, inputs), (92, 17))

    def test_flat_trees_and_transitive_dependencies(self):
        self.check(extra=[('VENDOR/', b''), (EARLY, b''), ('VENDOR/lib/', b'')])
        dep = self.target[VENDOR + 'modules.dep']
        self.check('dependency list', target={VENDOR + 'modules.dep': dep.replace(
            b' /vendor/lib/modules/qcom-rng.ko', b'', 1)})
        self.check('dependency order', target={VENDOR + 'modules.dep': dep.replace(
            b' /vendor/lib/modules/rng-core.ko', b'', 1)})
        self.check('dependency order', target={VENDOR + 'modules.dep': dep.replace(
            b'qcom-rng.ko /vendor/lib/modules/rng-core.ko', b'rng-core.ko /vendor/lib/modules/qcom-rng.ko')})

    def test_either_copy_changed_or_missing(self):
        for root, name in ((VENDOR, 'rmtfs_mem.ko'), (VENDOR, 'rng-core.ko'), (EARLY, 'rng-core.ko')):
            path = root + name
            with self.subTest(path=path):
                self.check('missing', target={path: None})
                self.check('differs from prebuilt', target={path: self.target[path] + b'drift'})
        self.check('differs from prebuilt', prebuilt={BASE + 'rng-core.ko': module('rng-core', extra=b'new=1\0')}, rehash=True)

    def test_inventory_and_module_selection(self):
        for path in (VENDOR + 'extra.ko', EARLY + 'rmtfs_mem.ko', EARLY + '7.3.8/modules.load',
                     VENDOR + 'modules.blocklist', EARLY + 'modules.options', 'IMAGES/vendor_dlkm.img',
                     'VENDOR_DLKM/lib/modules/rng-core.ko', 'VENDOR_BOOT/RAMDISK/lib/modules/modules.dep',
                     'ODM/lib/modules/extra.ko.xz', 'SYSTEM/etc/init/init.modules.rc'):
            with self.subTest(path=path):
                self.check('competing', target={path: b'extra'})
        self.check('missing', target={INIT: None})
        self.check('init.modules.rc differs', target={INIT: b'on post-fs\n'})

    def test_duplicate_traversal_and_linked_members(self):
        key = EARLY + 'rng-core.ko'
        self.check('ambiguous ZIP', extra=[(key, self.target[key])])
        self.check('ambiguous ZIP', extra=[(VENDOR + '../rng-core.ko', b'x')])
        self.check('ambiguous ZIP', pre_extra=[('SHA256SUMS', self.prebuilt['SHA256SUMS'])])
        for path in (key, VENDOR + 'modules.alias', 'BOOT/RAMDISK/lib', 'VENDOR/lib/', INIT):
            link = ZipInfo(path)
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            with self.subTest(path=path):
                self.check('regular|parent', target={path: None}, extra=[(link, b'target')])
        link = ZipInfo(BASE + 'rng-core.ko')
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.check('unsupported', prebuilt={link.filename: None}, pre_extra=[(link, b'elsewhere')])

    def test_complete_prebuilt_manifest(self):
        key = BASE + 'rng-core.ko'
        self.check('prebuilt payload', prebuilt={key: None}, rehash=True)
        self.check('prebuilt payload', prebuilt={BASE + 'extra.ko': b'other'}, rehash=True)
        for path in (key, CHECK['PREFIX'] + 'Image.gz', CHECK['PREFIX'] + 'sdm636-xiaomi-tulip.dtb',
                     'build-info/sdm660_android_defconfig.built'):
            self.check('differs from SHA256SUMS', prebuilt={path: b'drift'})
        sums = self.prebuilt['SHA256SUMS']
        for value in (sums + sums, sums.split(b'\n', 1)[1], sums + b'0' * 64 + b'  ghost\n'):
            self.check('SHA256SUMS', prebuilt={'SHA256SUMS': value})

    def test_module_identity_and_bounds(self):
        key = BASE + 'rng-core.ko'
        good = self.prebuilt[key]
        for data, error in ((good[:16], 'ARM64'), (good[:-1], 'signature'),
                            (good.replace(b'7.3.8', b'7.3.9'), 'vermagic'), (module('another'), 'name'),
                            (good[:40] + bytes([255]) * 8 + good[48:], 'sections'),
                            (good.replace(b'.modinfo', b'.debug_1'), 'modinfo'),
                            (module('rng-core', extra=b'depends=\0'), 'ambiguous dependencies')):
            with self.subTest(error=error):
                self.check(error, prebuilt={key: data}, rehash=True)

    def test_dependency_closure_and_early_order(self):
        for dep, failure in [('absent', 'absent'), ('qcom-rng', 'cyclic'), ('arm_smccc_trng', 'earlier')]:
            with self.subTest(dep=dep):
                self.check(failure, prebuilt={BASE + 'rng-core.ko': module('rng-core', dep)}, rehash=True)

    def test_android_indexes(self):
        for root in (VENDOR, EARLY):
            for name in CHECK['INDEXES']:
                self.check('missing', target={root + name: None})
            for name, data in [('modules.alias', b''), ('modules.alias', ALIAS * 2),
                               ('modules.softdep', b'softdep qcom_rng pre: other\n'),
                               ('modules.load', self.target[root + 'modules.load'].replace(b'\n', b' ', 1)),
                               ('modules.dep', self.target[root + 'modules.dep'].replace(b': /', b': /system/', 1))]:
                with self.subTest(root=root, index=name):
                    self.check('modules|dependency', target={root + name: data})

    def test_cli_pin_and_failures(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            target, inputs = Path(temp) / 'target.zip', Path(temp) / 'prebuilt.zip'
            target.write_bytes(archive(self.target))
            inputs.write_bytes(archive(self.prebuilt))
            pin = hashlib.sha256(inputs.read_bytes()).hexdigest()
            command = [sys.executable, '-I', '-B', SCRIPT, target, inputs, '--prebuilt-sha256']
            result = subprocess.run([*command, pin], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('92 staged vendor and 17 early', result.stdout)
            self.assertIn(pin, result.stdout)
            for value, fault in [('0' * 64, 'reviewed SHA-256'), (pin, 'zip file')]:
                target.write_bytes(b'not a zip')
                result = subprocess.run([*command, value], capture_output=True, text=True)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, '')
                self.assertIn(fault, result.stderr)
                self.assertNotIn('Traceback', result.stderr)


if __name__ == '__main__':
    unittest.main()
