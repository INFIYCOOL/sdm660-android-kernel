"""Validate the vendor path mapping and optionally mirror its bus on QEMU virt."""
import argparse
from pathlib import Path
import runpy
import struct
import subprocess
import unittest

root = Path(__file__).resolve().parents[1]
dt = runpy.run_path(str(root / 'scripts/tulip-vendor-dtb.py'))
stock = dt['stock_path'].read_bytes()
vendor = dt['vendor_path'].read_bytes()
nodes = dt['tree'](vendor)


class VendorPaths(unittest.TestCase):
    def test_vendor_only(self):
        dt['verify'](stock, vendor)
        self.assertEqual(nodes['/aliases']['mmc0'], b'/soc/sdhci@c0c4000\0')
        self.assertEqual(nodes['/aliases']['mmc1'], b'/soc/mmc@c084000\0')
        self.assertEqual(nodes['/soc/sdhci@c0c4000']['reg'][:4], bytes.fromhex('0c0c4000'))
        self.assertNotIn('/soc@0', nodes)

    def test_payload(self):
        args = 'console=tty0 androidboot.boot_devices=soc@0/c0c4000.mmc'
        image, args = dt['adapt'](b'kernel' + stock, args)
        self.assertEqual(image, b'kernel' + vendor)
        self.assertEqual(args, 'console=tty0 androidboot.boot_devices=soc/c0c4000.sdhci')
        with self.assertRaises(ValueError):
            dt['adapt'](image, args)
        with self.assertRaises(ValueError):
            dt['adapt'](b'kernel' + stock, args)

    def test_reject_alias_or_binding_changes(self):
        for damaged in (vendor.replace(b'/soc/serial@', b'/soc/denied@', 1),
                        vendor.replace(b'qcom,sdhci-msm-v5', b'qcom,sdhci-msm-v4', 1)):
            with self.assertRaises(ValueError):
                dt['verify'](stock, damaged)


def mirror_bus(guest):
    # Copy only the naming and address properties. No real controller driver
    # may bind or perform MMIO on the virtual machine.
    if '/soc' in dt['tree'](guest.read_bytes()):
        raise ValueError('expected a fresh QEMU virt DTB')
    controller = nodes['/aliases']['mmc0'].rstrip(b'\0').decode()
    bus = controller.rsplit('/', 1)[0]
    for path, compatible, properties in (
            (bus, 'simple-bus', ('#address-cells', '#size-cells', 'ranges')),
            (controller, 'test,tulip-path-only', ('reg',))):
        subprocess.run(['fdtput', '-p', '-t', 's', guest, path, 'compatible', compatible], check=True)
        for prop in properties:
            cells = [f'{v:x}' for v, in struct.iter_unpack('>I', nodes[path][prop])]
            subprocess.run(['fdtput', '-t', 'x', guest, path, prop, *cells], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--guest', type=Path)
    args = parser.parse_args()
    result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(VendorPaths))
    if not result.wasSuccessful():
        raise SystemExit(1)
    if args.guest:
        mirror_bus(args.guest)
