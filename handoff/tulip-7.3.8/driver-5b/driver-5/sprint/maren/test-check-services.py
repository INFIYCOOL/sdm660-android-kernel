"""Synthetic, in-memory target-files tests. No input data is printed."""
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
import runpy
import unittest
import warnings
from zipfile import ZipFile, ZipInfo

main = runpy.run_path(str(Path(__file__).with_name('check-services.py')))['main']
PROP = 'VENDOR/build.prop'
KM = 'VENDOR/etc/init/key.rc'
GK = 'ODM/etc/init/hw/board.rc'
FILES = {
    PROP: 'ro.product.vendor.device=tulip\n',
    KM: ('service keymaster-3-0 /vendor/bin/hw/android.hardware.keymaster@3.0-service-qti\n'
         '    class early_hal\n    user system\n    group system drmrpc\n'),
    GK: ('service gatekeeper-1-0 /vendor/bin/hw/android.hardware.gatekeeper@1.0-service-qti\n'
         '    user system\n    group system\n'),
}


def archive(changes=None, extra=()):
    buf = BytesIO()
    with ZipFile(buf, 'w') as package, warnings.catch_warnings():
        warnings.filterwarnings('ignore', 'Duplicate name:')
        for name, value in [*{**FILES, **(changes or {})}.items(), *extra]:
            if value is not None:
                package.writestr(name, value)
    return buf


class ServiceChecks(unittest.TestCase):
    def invoke(self, buf, expected=1):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = main([buf])
        self.assertEqual(result, expected)
        self.assertNotIn('SYNTHETIC_MARKER', out.getvalue() + err.getvalue())
        if expected:
            self.assertEqual(out.getvalue(), '')
            self.assertTrue(err.getvalue().startswith('BLOCKED'))
        else:
            self.assertEqual(err.getvalue(), '')
        return out.getvalue()

    def test_pair(self):
        self.assertEqual(self.invoke(archive(), 0).count('matches reference'), 2)

    def test_framework_client(self):
        path = 'SYSTEM/etc/init/gatekeeperd.rc'
        daemon = 'service gatekeeperd /system/bin/gatekeeperd\n    user system\n'
        self.invoke(archive({path: daemon}), 0)
        self.invoke(archive({path: daemon, GK: None}))
        self.invoke(archive({path: daemon + '    interface android.hardware.gatekeeper@1.0::IGatekeeper default'}))

    def test_combined_board_file(self):
        board = ('# service keymaster-3-0 ignored\n' + FILES[KM] + 'on boot\n    start other\n' +
                 FILES[GK] + 'service other /vendor/bin/other\n    user root\n')
        self.invoke(archive({KM: None, GK: None, 'VENDOR/etc/init/bouquet/tulip.rc': board}), 0)

    def test_numeric_and_group_difference(self):
        km = FILES[KM].replace('system drmrpc', '1000 \\\n    1026').replace('user system', 'user 1000 # owner')
        gk = FILES[GK].replace('group system', 'group 1000 1026')
        self.assertIn('differs from reference', self.invoke(archive({KM: km, GK: gk}), 0))

    def test_missing_inputs(self):
        for path in FILES:
            with self.subTest(path=path):
                self.invoke(archive({path: None}))

    def test_wrong_product_or_duplicate_property(self):
        self.invoke(archive({PROP: 'ro.product.vendor.device=whyred'}))
        self.invoke(archive({'VENDOR/etc/build.prop': FILES[PROP]}))

    def test_identity_options(self):
        for index, change in enumerate((
            FILES[GK].replace('user system', '# user system'), FILES[GK].replace('group system', ''),
            FILES[GK].replace('user system', 'user root'), FILES[GK] + 'user system\n',
            FILES[GK] + 'group system\n', FILES[GK] + 'override\n',
            FILES[GK].replace('user system', 'user SYNTHETIC_MARKER'),
            FILES[GK].replace('group system', 'group drmrpc'),
            FILES[GK].replace('user system', 'user ${unresolved}'),
            FILES[GK].replace('user system', 'user radio').replace('group system', 'group system drmrpc'),
            FILES[GK].replace('user system', 'on boot\nuser system'),
            FILES[GK].replace('user system', 'service other /vendor/bin/other\nuser system'),
            FILES[GK].replace('user system', 'import /odm/etc/init/other.rc\nuser system'),
        )):
            with self.subTest(index=index):
                self.invoke(archive({GK: change}))

    def test_wrong_binary_or_name(self):
        self.invoke(archive({GK: FILES[GK].replace('service-qti', 'service.software')}))
        self.invoke(archive({KM: FILES[KM].replace('keymaster-3-0', 'alternate')}))

    def test_competitors(self):
        for other in (FILES[KM], FILES[GK] + 'override\n',
                      'service alt /system/bin/alt\n interface android.hardware.keymaster@3.0::IKeymasterDevice default',
                      'service alt /vendor/bin/hw/android.hardware.gatekeeper@1.0-service.software'):
            self.invoke(archive({'SYSTEM/etc/init/other.rc': other}))
        self.invoke(archive({KM: FILES[KM] * 2}))

    def test_ambiguous_archive(self):
        self.invoke(archive(extra=[(KM, FILES[KM])]))
        self.invoke(archive({'VENDOR/etc/../init/SYNTHETIC_MARKER.rc': 'x'}))
        link = ZipInfo('VENDOR/etc/init/link.rc')
        link.external_attr = 0o120777 << 16
        self.invoke(archive(extra=[(link, 'SYNTHETIC_MARKER')]))

    def test_malformed_inputs(self):
        self.invoke(BytesIO(b'SYNTHETIC_MARKER'))
        for bad in (b'\xff', 'x' * (1024 * 1024 + 1), 'service broken', 'user\0', '# x\\\nuser system'):
            self.invoke(archive({'VENDOR/etc/init/SYNTHETIC_MARKER.rc': bad}))


if __name__ == '__main__':
    unittest.main(verbosity=2)
