"""Exercise the Tulip make inputs independently of an AOSP checkout."""
from pathlib import Path
import subprocess
import unittest

ANDROID = Path(__file__).resolve().parents[1] / 'android'
DEVICE = Path('device/generic/sdm660/tulip')
MAKEFILE = '''include device/generic/sdm660/tulip/device.mk
include device/generic/sdm660/tulip/BoardConfig.mk
all:
\t@echo '$(BOARD_KERNEL_CMDLINE)'
\t@echo '$(PRODUCT_COPY_FILES)'
'''


class Product(unittest.TestCase):
    def config(self, *args):
        cmd = ['make', '-s', '-f', '-', 'TARGET_COPY_OUT_RAMDISK=root',
               'TARGET_COPY_OUT_VENDOR=vendor', 'TARGET_PRODUCT=tulip_demo', *args]
        result = subprocess.run(cmd, input=MAKEFILE, cwd=ANDROID, text=True,
                                capture_output=True, check=True)
        kernel, copies = result.stdout.strip().splitlines()
        self.assertNotIn('androidboot.selinux=permissive', kernel)
        paths = {}
        for pair in copies.split():
            src, dst = pair.split(':', 1)
            self.assertNotIn(dst, paths)
            paths[dst] = ANDROID / src
        self.assertEqual(paths['root/fstab.tulip'], paths['vendor/etc/fstab.tulip'])
        return kernel.split(), paths

    def test_default_and_init(self):
        cmd, paths = self.config()
        self.assertIn('androidboot.hardware=tulip', cmd)
        self.assertNotIn('androidboot.super_partition=system', cmd)
        self.assertEqual(paths['root/fstab.tulip'].name, 'fstab.ramdisk')
        rc = paths['vendor/etc/init/hw/init.tulip.rc'].read_text()
        imports = [s.split()[1] for s in rc.splitlines() if s.startswith('import ')]
        self.assertEqual(imports, ['/vendor/etc/init/hw/init.tulip.usb.rc'])
        self.assertIn('setprop sys.usb.configfs 1', paths[imports[0][1:]].read_text())
        self.assertIn('setprop sys.usb.controller a800000.usb', rc)
        self.assertIn('on post-fs\n', paths['vendor/etc/init/init.modules.rc'].read_text())
        self.assertIn('/vendor/bin/start_remoteprocs.sh', rc.split('on late-fs\n')[1].split('\n\n')[0])
        for stage in ('--early', '--late'):
            self.assertIn('mount_all /vendor/etc/fstab.tulip ' + stage, rc)

    def test_retrofit(self):
        cmd, paths = self.config('TARGET_PRODUCT=tulip', f'TULIP_FSTAB={DEVICE}/fstab.retrofit-f2fs')
        self.assertEqual(cmd.count('androidboot.super_partition=system'), 1)
        data = paths['vendor/etc/fstab.tulip'].read_text()
        self.assertNotIn('formattable', data)
        rows = [line.split() for line in data.splitlines() if line and line[0] != '#']
        self.assertTrue(all(len(row) == 5 for row in rows))
        by_mount = {row[1]: row for row in rows}
        self.assertEqual(len(by_mount), len(rows))
        for name in ('system', 'system_ext', 'product', 'vendor', 'odm'):
            row = by_mount['/' + name]
            self.assertEqual((row[0], row[2], row[4]), (name, 'ext4', 'wait,logical,first_stage_mount'))
        self.assertEqual(by_mount['/metadata'][0], '/dev/block/by-name/logdump')
        for path in ('/data', '/cache'):
            self.assertEqual(by_mount[path][2], 'f2fs')
        self.assertIn('fileencryption=aes-256-xts:aes-256-cts:v2+emmc_optimized',
                      by_mount['/data'][4].split(','))
        diagnostic = (ANDROID / DEVICE / 'fstab.retrofit').read_text()
        self.assertNotIn(' /data ', diagnostic)
        self.assertIn('/metadata ext4 ro,', diagnostic)


if __name__ == '__main__':
    unittest.main()
