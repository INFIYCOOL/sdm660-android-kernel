"""Exercise the offline policy prerequisite gate with synthetic policy files."""
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / 'check-label.py'
declaration = runpy.run_path(str(SCRIPT))['declaration']


class LabelGate(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.public = self.root / 'public'
        self.public.mkdir()
        self.device = self.public / 'device.te'

    def test_typed_public_declaration(self):
        self.device.write_text('# devices\ntype tee_device, dev_type, mlstrustedobject;\n')
        self.assertEqual(declaration(self.public), (self.device, 2))

    def test_private_mapping_is_not_a_declaration(self):
        (self.root / 'private').mkdir()
        (self.root / 'private/device.te').write_text('type tee_device, dev_type;\n')
        (self.public / 'file_contexts').write_text('/dev/qseecom u:object_r:tee_device:s0\n')
        self.device.write_text('# type tee_device, dev_type;\ntype tee_device_extra, dev_type;\n')
        with self.assertRaisesRegex(ValueError, 'found 0'):
            declaration(self.public)

    def test_public_untyped_label_is_rejected(self):
        self.device.write_text('type tee_device;\n')
        with self.assertRaisesRegex(ValueError, 'dev_type'):
            declaration(self.public)

    def test_missing_public_source_is_blocked(self):
        with self.assertRaisesRegex(ValueError, 'No public'):
            declaration(self.public)

    def test_conditional(self):
        self.device.write_text("starting_at_board_api(202504, `\n type tee_device, dev_type;\n')\n")
        with self.assertRaisesRegex(ValueError, 'conditional'):
            declaration(self.public)

    def test_duplicate(self):
        self.device.write_text('type tee_device, dev_type;\n' * 2)
        with self.assertRaisesRegex(ValueError, 'found 2'):
            declaration(self.public)

    def test_selected_public_snapshot(self):
        api = self.root / 'prebuilts/api/202504/public'
        api.mkdir(parents=True)
        (api / 'device.te').write_text('type tee_device, dev_type;\n')
        command = [sys.executable, '-IB', SCRIPT, HERE.parents[5] / 'android', self.root, '--api']
        good = subprocess.run([*command, '202504'], capture_output=True, text=True, check=True)
        self.assertIn(str(api / 'device.te'), good.stdout)
        self.assertIn('whyred selects device/generic/sdm660/tulip/sepolicy 0', good.stdout)
        bad = subprocess.run([*command, '202404'], capture_output=True, text=True)
        self.assertEqual(bad.returncode, 1)
        self.assertIn('202404/public', bad.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
