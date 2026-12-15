"""Synthetic split ELF fixtures. All test files stay under this directory."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import runpy
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
SCRIPT = HERE / 'inventory.py'
inventory = runpy.run_path(str(SCRIPT))


def mdt(bits, lengths, gap=0):
    wide = bits == 64
    size, stride = (64, 56) if wide else (52, 32)
    ident = b'\x7fELF' + bytes([2 if wide else 1, 1, 1])
    head = struct.pack('<16sHHI' + ('QQQ' if wide else 'III') + 'I6H', ident, 0, 0, 1,
                       0, size + gap, 0, 0, size, stride, len(lengths), 0, 0, 0)
    rows = []
    for i, length in enumerate(lengths):
        kind, flags = (0 if i == 0 else 1), (2 << 24 if i == 1 else 0)
        if wide:
            rows.append(struct.pack('<II6Q', kind, flags, 0, 0, 0, length, 0, 0))
        else:
            rows.append(struct.pack('<8I', kind, 0, 0, 0, length, 0, flags, 0))
    return head + bytes(gap) + b''.join(rows)


class Inventory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.root = self.folder / 'SYNTHETIC_MARKER'
        self.root.mkdir()

    def add(self, name, bits=32, lengths=(7, 11, 13), gap=0):
        head = self.root / (name + '.mdt')
        head.write_bytes(mdt(bits, lengths, gap))
        for index, size in enumerate(lengths):
            with head.with_suffix(f'.b{index:02}').open('wb') as part:
                part.truncate(size)
        return head

    def report(self, ok=False, path=None):
        output = io.StringIO()
        with redirect_stdout(output):
            code = inventory['main']([str(path or self.root)])
        result = json.loads(output.getvalue())
        self.assertNotIn('SYNTHETIC_MARKER', output.getvalue())
        self.assertNotIn(str(self.folder), output.getvalue())
        self.assertEqual(code, int(not ok), result)
        self.assertEqual(result['layout_complete'], ok)
        self.assertIn('product_match_unverified', result['limitations'])
        return result['sets']

    def test_class_selects_library(self):
        self.add('keymaster', 64, (17, 19), gap=11)
        self.add('keymaster64', 32)
        self.add('cmnlib64', 64)
        self.add('cmnlib', 32)
        rows = self.report(True)
        self.assertEqual(rows['keymaster']['requires'], 'cmnlib64')
        self.assertEqual(rows['keymaster64']['requires'], 'cmnlib')
        self.assertEqual(rows['keymaster']['image_bytes'], 64 + 11 + 112 + 36)
        self.assertEqual(rows['keymaster64']['image_bytes'], 52 + 96 + 31)

    def test_library_prerequisite(self):
        self.add('keymaster', 64)
        self.add('cmnlib')
        self.assertEqual(self.report()['keymaster']['dependency'], 'absent')
        self.add('cmnlib64', 32)
        self.assertEqual(self.report()['cmnlib64']['status'], 'wrong_library_class')
        self.add('cmnlib64', 64)
        (self.root / 'cmnlib64.b00').unlink()
        self.assertEqual(self.report()['keymaster']['dependency'], 'segment_mismatch')

    def test_no_app(self):
        self.report()
        self.add('cmnlib')
        self.report()

    def test_zero_sized_piece_still_required(self):
        self.add('keymaster', lengths=(1, 0, 3))
        self.add('cmnlib')
        self.report(True)
        (self.root / 'keymaster.b01').unlink()
        self.assertEqual(self.report()['keymaster']['missing'], [1])

    def test_numbered_metadata_hash_and_extra(self):
        self.add('keymaster')
        self.add('cmnlib')
        (self.root / 'keymaster.b00').unlink()
        (self.root / 'keymaster.b01').write_bytes(b'')
        (self.root / 'keymaster.b02').write_bytes(b'X' * 14)
        (self.root / 'keymaster.b03').touch()
        row = self.report()['keymaster']
        self.assertEqual((row['missing'], row['wrong_length'], row['extra']), ([0], [1, 2], [3]))

    def test_invalid_elf_and_table(self):
        self.add('cmnlib')
        head = self.add('keymaster', 64)
        valid = head.read_bytes()
        for offset, bad in ((0, b'BAD!'), (4, b'\x03'), (5, b'\x02'), (6, b'\x00'),
                            (32, bytes(8)), (32, b'\xff' * 8), (54, b'\x20'),
                            (56, b'\x00'), (56, b'\x65')):
            with self.subTest(offset=offset):
                head.write_bytes(valid[:offset] + bad + valid[offset + len(bad):])
                expected = 'invalid_elf' if offset < 7 else 'invalid_table'
                self.assertEqual(self.report()['keymaster']['status'], expected)
        for size in (0, 6, 51, 63, len(valid) - 1):
            head.write_bytes(valid[:size])
            self.assertIn(self.report()['keymaster']['status'], ('truncated_mdt', 'invalid_table'))

    def test_limits(self):
        self.add('keymaster', lengths=(1,) * 100)
        self.add('cmnlib')
        self.assertEqual(self.report(True)['keymaster']['segments'], 100)
        for sizes, reason in (((0, 0), 'empty_segments'), ((2**64 - 1,), 'length_overflow'),
                              ((2**32 - 200, 100), 'length_overflow')):
            (self.root / 'keymaster.mdt').write_bytes(mdt(64, sizes))
            self.assertEqual(self.report()['keymaster']['status'], reason)

    def test_provisional_budget_separate_from_framing(self):
        self.add('cmnlib')
        limit = 4 * 1024 * 1024
        self.add('keymaster', lengths=(limit - 84,))
        self.assertTrue(self.report(True)['keymaster']['within_4mib'])
        self.add('keymaster', lengths=(limit - 83,))
        self.assertFalse(self.report(True)['keymaster']['within_4mib'])

    def test_other_incomplete_sets(self):
        self.add('keymaster')
        self.add('cmnlib')
        (self.root / 'keymaster64.b00').touch()
        self.assertEqual(self.report()['keymaster64']['status'], 'orphan_segments')
        (self.root / 'keymaster64.b00').unlink()
        for bad in ('cmnlib.b0', 'keymaster.b100', 'KEYMASTER.MDT', 'keymaster.B00', 'keymaster.b01.bak'):
            path = self.root / bad
            path.touch()
            self.assertIn('ambiguous_names', [row['status'] for row in self.report().values()])
            path.unlink()

    def test_links_and_nonregular_files(self):
        self.add('keymaster')
        self.add('cmnlib')
        for name in ('keymaster.mdt', 'keymaster.b00'):
            path = self.root / name
            old = path.read_bytes()
            path.unlink()
            path.symlink_to(self.root / 'cmnlib.mdt')
            self.assertEqual(self.report()['keymaster']['status'], 'linked_or_nonregular')
            path.unlink()
            os.mkfifo(path)
            self.assertEqual(self.report()['keymaster']['status'], 'linked_or_nonregular')
            path.unlink()
            path.write_bytes(old)
        os.link(self.root / 'keymaster.b01', self.folder / 'second')
        self.assertEqual(self.report()['keymaster']['status'], 'linked_or_nonregular')

    def test_directory_symlink(self):
        self.add('keymaster')
        self.add('cmnlib')
        alias = self.folder / 'alias'
        alias.symlink_to(self.root)
        self.assertEqual(self.report(path=alias), {})
        self.assertEqual(self.report(path=self.folder / 'missing'), {})

    def test_metadata_only_and_allowlist(self):
        self.add('keymaster')
        self.add('cmnlib')
        os.mkfifo(self.root / 'gatekeeper.mdt')
        (self.root / 'SYNTHETIC_MARKER.b00').touch()
        original = os.open
        opened = []

        def observe(name, flags, *args, **kwargs):
            self.assertEqual(flags & os.O_ACCMODE, os.O_RDONLY)
            self.assertFalse(flags & (os.O_CREAT | os.O_TRUNC | os.O_APPEND))
            if not flags & os.O_DIRECTORY:
                opened.append(name)
            return original(name, flags, *args, **kwargs)

        with patch.object(os, 'open', observe):
            rows = self.report(True)
        self.assertEqual(opened, ['keymaster.mdt', 'cmnlib.mdt'])
        self.assertEqual(set(rows), {'keymaster', 'keymaster64', 'cmnlib', 'cmnlib64'})

    def test_changed_input(self):
        self.add('keymaster')
        self.add('cmnlib')
        read = os.pread

        def replace(*args):
            (self.root / 'keymaster.b00').write_bytes(b'changed')
            return read(*args)

        with patch.object(os, 'pread', replace):
            self.assertEqual(self.report(), {})

    def test_cli(self):
        self.add('keymaster64', 64)
        self.add('cmnlib64', 64)
        for args, code in (([self.root], 0), ([self.root / 'missing'], 1), ([], 2)):
            result = subprocess.run([sys.executable, '-I', '-B', SCRIPT, *args], text=True,
                                    capture_output=True, timeout=5)
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertNotIn('SYNTHETIC_MARKER', result.stdout + result.stderr)
            if code != 2:
                self.assertEqual(result.stderr, '')
                self.assertEqual(json.loads(result.stdout)['layout_complete'], code == 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
