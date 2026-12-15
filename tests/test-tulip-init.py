"""Check Tulip init actions against Android 16 mount outcomes without a device."""
from pathlib import Path
import unittest


DEVICE = Path(__file__).resolve().parents[1] / 'android/device/generic/sdm660/tulip'


def sections():
    for line in (DEVICE / 'init.tulip.rc').read_text().replace('\\\n', ' ').splitlines():
        words = line.partition('#')[0].split()
        if not words:
            continue
        if words[0] in ('on', 'service', 'import'):
            header = words
        else:
            yield header, words


def data_actions(properties):
    # Event + property actions test the current values when the event is dequeued.
    for header, cmd in sections():
        if header[0] != 'on':
            continue
        if cmd not in (['start', 'rmtfs'], ['start', 'tqftpserv']) and not any(
                arg.startswith('/data/vendor/') for arg in cmd):
            continue
        event = header[1]
        for condition in header[3::2]:
            key, expected = condition.removeprefix('property:').split('=', 1)
            actual = properties.get(key, '')
            if not (actual == expected or (expected == '*' and actual)):
                break
        else:
            yield event, cmd


class TulipInit(unittest.TestCase):
    def test_product_mount_phases(self):
        mounts = [(header, cmd) for header, cmd in sections() if cmd[0] == 'mount_all']
        self.assertCountEqual(mounts, [
            (['on', 'fs'], ['mount_all', '/vendor/etc/fstab.tulip', '--early']),
            (['on', 'late-fs'], ['mount_all', '/vendor/etc/fstab.tulip', '--late']),
        ])
        # Only --late reports the encryption result to Android's queue_fs_event.
        for layout, early in [('fstab.ramdisk', []), ('fstab.retrofit-f2fs', ['/cache'])]:
            rows = [line.split() for line in (DEVICE / layout).read_text().splitlines()
                    if line and not line.startswith('#')]
            for (_, event), (_, _, mode) in mounts:
                with self.subTest(layout=layout, phase=event):
                    eligible = [path for _, path, _, _, flags in rows
                                if 'first_stage_mount' not in flags and 'voldmanaged=' not in flags
                                and ('latemount' in flags.split(',')) == (mode == '--late')]
                    self.assertEqual(eligible, early if event == 'fs' else ['/data'])

    def test_vendor_data_requires_mounted_fbe(self):
        # fs_mgr sets ro.fstype.data after mounting userdata and ro.crypto.type
        # for FBE. Android queues post-fs-data even when mount_all failed.
        for props in ({}, {'ro.crypto.type': 'file'}, {'ro.fstype.data': 'f2fs'},
                      {'ro.fstype.data': 'f2fs', 'ro.crypto.type': 'none'}):
            with self.subTest(props=props):
                self.assertEqual(list(data_actions(props)), [])
        for filesystem in ('f2fs', 'ext4'):
            with self.subTest(filesystem=filesystem):
                actions = list(data_actions({'ro.fstype.data': filesystem, 'ro.crypto.type': 'file'}))
                self.assertEqual({event for event, _ in actions}, {'post-fs-data'})
                starts = [cmd[1] for _, cmd in actions if cmd[0] == 'start']
                self.assertEqual(starts, ['tqftpserv', 'rmtfs'])
                directories = [cmd[1] for _, cmd in actions if cmd[0] == 'mkdir']
                self.assertIn('/data/vendor/tmp/tqftpserv', directories)
                self.assertIn('/data/vendor/wifi/wpa/sockets', directories)

    def test_modem_service_lifecycle(self):
        rc = list(sections())
        for name in ('tqftpserv', 'rmtfs'):
            options = [cmd for header, cmd in rc if header[:2] == ['service', name]]
            self.assertIn(['disabled'], options)
            self.assertNotIn(['shutdown', 'critical'], options)
        # A direct stop bypasses rmtfs's SIGTERM handler for stopping MSS.
        shutdown = [cmd for header, cmd in rc if header[:2] == ['on', 'shutdown']]
        self.assertNotIn(['stop', 'rmtfs'], shutdown)


if __name__ == '__main__':
    unittest.main()
