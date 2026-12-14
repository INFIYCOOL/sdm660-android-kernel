"""Generate synthetic Android ELF headers and ZIPs. No HAL files are needed."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import BytesIO, StringIO
import json
from pathlib import Path
import runpy
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED


HERE = Path(__file__).resolve().parent
SCRIPT = HERE / 'check-hal-binaries.py'
main = runpy.run_path(str(SCRIPT))['main']
KM = 'VENDOR/bin/hw/android.hardware.keymaster@3.0-service-qti'
GK = 'VENDOR/bin/hw/android.hardware.gatekeeper@1.0-service-qti'
PROP = 'VENDOR/build.prop'
RC = 'VENDOR/etc/init/test.rc'
FP = 'example/test/tulip:15/TEST.1/123:user/release-keys'
INIT = '''service keymaster-3-0 /vendor/bin/hw/android.hardware.keymaster@3.0-service-qti
    user system
    group system drmrpc
service gatekeeper-1-0 /vendor/bin/hw/android.hardware.gatekeeper@1.0-service-qti
    user system
    group system
'''


def elf(bits, machine=None, interpreter=None, count=1, flags=5, entry=256):
    wide = bits == 64
    if machine is None:
        machine = 183 if wide else 40
    if interpreter is None:
        interpreter = b'/system/bin/linker64\0' if wide else b'/system/bin/linker\0'
    header_size, stride = (64, 56) if wide else (52, 32)
    ident = b'\x7fELF' + bytes([2 if wide else 1, 1, 1])
    header = struct.pack('<16sHHI' + ('QQQ' if wide else 'III') + 'I6H',
                         ident, 3, machine, 1, entry, header_size, 0, 0,
                         header_size, stride, count + 1, 0, 0, 0)

    def segment(kind, offset, size, permissions):
        if wide:
            return struct.pack('<II6Q', kind, permissions, offset, offset, 0, size, size, 1)
        return struct.pack('<8I', kind, offset, offset, 0, size, size, permissions, 1)

    table = segment(3, 320, len(interpreter), 4) * count + segment(1, 0, 384, flags)
    return ((header + table).ljust(320, b'\0') + interpreter).ljust(384, b'\0')


def digest(data):
    return hashlib.sha256(data).hexdigest()


class HalBinaries(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(folder.cleanup)
        self.record = Path(folder.name) / 'reference.json'
        self.files = {PROP: f'ro.product.vendor.device=tulip\nro.vendor.build.fingerprint={FP}\n',
                      RC: INIT, KM: elf(64), GK: elf(32)}
        self.expected = {'vendor_fingerprint': FP,
                         'keymaster-3-0': {'abi': 'arm64', 'sha256': digest(self.files[KM])},
                         'gatekeeper-1-0': {'abi': 'arm', 'sha256': digest(self.files[GK])}}

    def archive(self, extra=(), modes=None):
        buf = BytesIO()
        with ZipFile(buf, 'w') as package, warnings.catch_warnings():
            warnings.filterwarnings('ignore', 'Duplicate name:')
            for path, data in [*self.files.items(), *extra]:
                info = ZipInfo(path)
                info.create_system = 3
                mode = 0o100755 if path in (KM, GK) else 0o100644
                info.external_attr = (modes or {}).get(path, mode) << 16
                package.writestr(info, data, compress_type=ZIP_DEFLATED)
        return buf

    def verify(self, message=None, archive=None, text=None):
        self.record.write_text(json.dumps(self.expected) if text is None else text)
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([archive or self.archive(), self.record])
        self.assertEqual(code, int(message is not None), err.getvalue())
        if message is None:
            self.assertIn('keymaster-3-0', out.getvalue())
            self.assertIn('gatekeeper-1-0', out.getvalue())
            self.assertEqual(err.getvalue(), '')
        else:
            self.assertEqual(out.getvalue(), '')
            self.assertIn(message, err.getvalue())
        for marker in (FP, 'SYNTHETIC_MARKER', digest(elf(64))):
            self.assertNotIn(marker, out.getvalue() + err.getvalue())
        return err.getvalue()

    def test_mixed_pair(self):
        self.verify()

    def test_same_abi_pair(self):
        self.files[GK] = elf(64) + b'other'
        self.expected['gatekeeper-1-0'] = {'abi': 'arm64', 'sha256': digest(self.files[GK])}
        self.verify()

    def test_cli(self):
        path = self.record.with_name('synthetic.zip')
        path.write_bytes(self.archive().getvalue())
        self.record.write_text(json.dumps(self.expected))
        for args, code in (([path, self.record], 0), ([path], 2), ([path, path.with_suffix('.missing')], 1)):
            result = subprocess.run([sys.executable, '-I', '-B', SCRIPT, *args],
                                    text=True, capture_output=True, timeout=5)
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertNotIn('Traceback', result.stderr)

    def test_both_executables_required(self):
        for path in (KM, GK):
            data = self.files.pop(path)
            self.verify('missing executable', self.archive(extra=[(path.replace('VENDOR/', 'ODM/'), data)]))
            self.files[path] = data

    def test_declarations_required(self):
        self.files[RC] = INIT.replace('user system', 'user root')
        self.verify('system UID')
        self.files[RC] = INIT.replace('3.0-service-qti', '3.0-service-other')
        self.verify('competing')

    def test_identity(self):
        original = self.files[PROP]
        for change in (original.replace('/123:', '/456:'), original.splitlines()[0],
                       original + 'ro.vendor.build.fingerprint=' + FP):
            self.files[PROP] = change
            self.verify('fingerprint')
        self.files[PROP] = original.replace('device=tulip', 'device=other')
        self.verify('Tulip vendor device')

    def test_swapped_or_changed_bytes(self):
        for path in (KM, GK):
            old = self.files[path]
            self.files[path] = old + b'SYNTHETIC_MARKER'
            self.verify('SHA-256 mismatch')
            self.files[path] = old
        self.files[KM], self.files[GK] = self.files[GK], self.files[KM]
        self.verify('SHA-256 mismatch')

    def test_ambiguous_members(self):
        self.verify('Ambiguous ZIP', self.archive(extra=[(KM, self.files[KM])]))
        self.verify('Ambiguous ZIP', self.archive(extra=[('VENDOR/../SYNTHETIC_MARKER', '')]))
        self.verify('parent', self.archive(extra=[('VENDOR/bin', 'SYNTHETIC_MARKER')],
                                           modes={'VENDOR/bin': stat.S_IFLNK | 0o777}))
        self.verify('directory', self.archive(extra=[(GK + '/', '')]))
        self.verify('unreadable', BytesIO(b'SYNTHETIC_MARKER'))

    def test_member_modes(self):
        for mode in (0o100644, 0o120777, 0o040755, 0o010755, 0o755):
            with self.subTest(mode=mode):
                self.verify('regular executable', self.archive(modes={GK: mode}))

    def test_size_limit(self):
        for data in (b'', bytes(16 * 1024 * 1024 + 1)):
            self.files[GK] = data
            self.verify('empty or oversized')

    def test_reference_schema(self):
        text = json.dumps(self.expected)
        for bad in ('{', 'null', '[]', text.replace('"abi":', '"abi":"arm", "abi":', 1),
                    text.replace('arm64', 'x86'), text.replace('sha256', 'missing'),
                    text.replace('keymaster-3-0', 'keymaster'), text.replace('gatekeeper-1-0', 'other'),
                    text.replace(digest(elf(32)), 'SYNTHETIC_MARKER'), text.replace('tulip', 'other'),
                    ' ' * 16385):
            self.verify('BLOCKED', text=bad)

    def pinned_failure(self, data, reason, path=KM):
        name = 'keymaster-3-0' if path == KM else 'gatekeeper-1-0'
        with patch.dict(self.files, {path: data}), patch.dict(self.expected[name], sha256=digest(data)):
            self.assertIn(name, self.verify(reason))

    def test_wrong_class_or_machine(self):
        self.pinned_failure(elf(32), 'class')
        self.pinned_failure(elf(64, machine=40), 'machine')
        self.pinned_failure(elf(32, machine=183), 'machine', GK)
        self.pinned_failure(elf(64), 'class', GK)

    def test_interpreter(self):
        for path, bits in ((KM, 64), (GK, 32)):
            for count in (0, 2):
                self.pinned_failure(elf(bits, count=count), 'interpreter', path)
            for value in (b'/system/bin/linker32\0', b'/system/bin/linker\0extra',
                          b'/system/bin/linker64!', b'/vendor/bin/linker\0', b''):
                self.pinned_failure(elf(bits, interpreter=value), 'interpreter', path)

    def test_identification_and_pie(self):
        self.pinned_failure(b'SYNTHETIC_MARKER', 'identification')
        for offset, value in ((0, 0), (5, 2), (6, 0), (16, 2), (20, 0)):
            data = bytearray(elf(64))
            data[offset] = value
            self.pinned_failure(bytes(data), 'identification' if offset < 16 else 'PIE')

    def test_program_header_bounds(self):
        for offset, value in ((32, 0), (33, 255), (52, 0), (54, 0), (56, 0), (57, 255)):
            data = bytearray(elf(64))
            data[offset] = value
            self.pinned_failure(bytes(data), 'program header')
        self.pinned_failure(elf(64)[:128], 'program header')
        self.pinned_failure(elf(32)[:140], 'outside file', GK)
        self.pinned_failure(elf(64)[:-1], 'outside file')

    def test_load_and_entry(self):
        self.pinned_failure(elf(64, flags=4), 'entry outside')
        self.pinned_failure(elf(64, entry=384), 'entry outside')
        self.pinned_failure(elf(32, entry=0), 'entry outside', GK)
        data = bytearray(elf(64))
        struct.pack_into('<Q', data, 64 + 56 + 40, 128)
        self.pinned_failure(bytes(data), 'invalid load segment')


if __name__ == '__main__':
    unittest.main(verbosity=2)
