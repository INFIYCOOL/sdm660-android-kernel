"""Exercise the offline CLI using only generated files in this directory."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
RAM = 'root/fstab.tulip'
VENDOR = 'vendor/etc/fstab.tulip'
INIT = 'vendor/etc/init/hw/init.tulip.rc'
PROP = 'vendor/build.prop'
BOOT = 'cmdline'
FINGERPRINT = 'example/test/tulip:15/TEST.1/123:user/release-keys'
POLICY = 'aes-256-xts:aes-256-cts:v2+emmc_optimized'
COMMAND = ('init=/init androidboot.hardware=tulip androidboot.super_partition=system '
           'androidboot.boot_devices=soc@0/c0c4000.mmc')
RC = '''on fs
    mount_all /vendor/etc/fstab.tulip --early
    swapon_all /vendor/etc/fstab.tulip
on late-fs
    mount_all /vendor/etc/fstab.tulip --late
'''
FSTAB = '''# Synthetic input
system /system ext4 ro,barrier=1 wait,logical,first_stage_mount
system_ext /system_ext ext4 ro,barrier=1 wait,logical,first_stage_mount
product /product ext4 ro,barrier=1 wait,logical,first_stage_mount
vendor /vendor ext4 ro,barrier=1 wait,logical,first_stage_mount
odm /odm ext4 ro,barrier=1 wait,logical,first_stage_mount
/dev/block/by-name/logdump /metadata ext4 noatime,nosuid,nodev,discard wait,first_stage_mount
/dev/block/by-name/cache /cache f2fs noatime,nosuid,nodev,discard,background_gc=off,inline_xattr,fsync_mode=nobarrier wait
/dev/block/by-name/userdata /data f2fs noatime,nosuid,nodev,discard,background_gc=off,inline_xattr,fsync_mode=nobarrier latemount,wait,fileencryption=aes-256-xts:aes-256-cts:v2+emmc_optimized,quota
/devices/platform/soc@0/c084000.mmc/mmc_host/mmc* auto auto defaults voldmanaged=sdcard1:auto
'''


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


class Retrofit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(tmp.cleanup)
        self.stage = Path(tmp.name) / 'stage'
        self.evidence = Path(tmp.name) / 'review.json'
        self.props = ('ro.product.vendor.device=tulip\n'
                      f'ro.vendor.build.fingerprint={FINGERPRINT}\n')
        self.files = {RAM: FSTAB, VENDOR: FSTAB, INIT: RC, BOOT: COMMAND, PROP: self.props}
        self.record = dict(vendor_fingerprint=FINGERPRINT, fstab_sha256=digest(FSTAB),
                           init_sha256=digest(RC), fileencryption=POLICY,
                           metadata_encryption='absent', keydirectory='absent')
        for name, text in self.files.items():
            self.write(name, text)
        self.review()

    def write(self, name, text):
        path = self.stage / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='ascii')

    def review(self, **changes):
        self.evidence.write_text(json.dumps({**self.record, **changes}), encoding='ascii')

    def check(self, issue=None):
        result = subprocess.run([sys.executable, '-I', '-B', HERE / 'check-retrofit.py',
                                 self.stage, self.evidence], capture_output=True, text=True,
                                timeout=5)
        self.assertEqual(result.returncode, int(issue is not None), result.stderr)
        if issue is None:
            self.assertIn('PASS', result.stdout)
            self.assertIn('unknown', result.stdout)
            self.assertEqual(result.stderr, '')
        else:
            self.assertEqual(result.stdout, '')
            self.assertIn(issue, result.stderr)
            self.assertNotIn('Traceback', result.stderr)
        self.assertNotIn(FINGERPRINT, result.stdout + result.stderr)

    def test_reviewed_profile(self):
        self.check()
        for name, text in self.files.items():
            self.assertEqual((self.stage / name).read_bytes(), text.encode())

    def test_physical_demo_either_copy(self):
        demo = ('/dev/block/by-name/system /system erofs ro wait,first_stage_mount\n'
                '/dev/block/by-name/vendor /vendor ext4 ro wait,first_stage_mount\n'
                '/dev/block/by-name/userdata /data ext4 discard wait,formattable,quota\n')
        for path in (RAM, VENDOR):
            with self.subTest(path=path):
                self.write(path, demo)
                self.check('physical')
                self.write(path, FSTAB)

    def test_five_required_once(self):
        for line in FSTAB.splitlines(True)[1:6]:
            with self.subTest(volume=line.split()[0]):
                self.write(RAM, FSTAB.replace(line, ''))
                self.check('missing ' + line.split()[1])
                self.write(RAM, FSTAB + line)
                self.check('duplicate')

    def test_mixed_or_diagnostic(self):
        for old, new, issue in [('vendor /vendor', '/dev/block/by-name/vendor /vendor', 'physical'),
                                ('logical,', '', '/system'), ('ro,barrier', 'rw,barrier', '/system'),
                                ('logdump', 'metadata', '/metadata'), ('ext4 noatime', 'ext4 ro,noload', '/metadata'),
                                ('/cache f2fs', '/cache ext4', '/cache'), ('/odm ext4', '/odm erofs', '/odm')]:
            with self.subTest(old=old):
                self.write(VENDOR, FSTAB.replace(old, new))
                self.check(issue)
        self.write(VENDOR, '\n'.join(FSTAB.splitlines()[:7]))
        self.check('missing /cache')

    def test_userdata_policy_even_with_matching_hash(self):
        for old, new in [('userdata', 'cache'), ('/data f2fs', '/data ext4'), ('latemount,', ''),
                         ('+emmc_optimized', ''), (',quota', ''), ('fileencryption=' + POLICY, 'encryptable=footer'),
                         (',quota', ',quota,formattable'), (',quota', ',quota,forceencrypt=footer'),
                         (',quota', ',quota,keydirectory=/metadata/test'),
                         (',quota', ',quota,metadata_encryption=aes-256-xts'),
                         (',quota', ',quota,fileencryption=' + POLICY)]:
            with self.subTest(new=new, old=old):
                changed = FSTAB.replace(old, new)
                self.write(RAM, changed)
                self.write(VENDOR, changed)
                self.review(fstab_sha256=digest(changed))
                self.check('/data')

    def test_wrong_init_selection_even_if_pinned(self):
        for altered in (RC.replace('--late', '--early'), RC.replace('on fs', 'on post-fs'),
                        RC.replace('on late-fs', 'on fs'), RC.replace('mount_all', '# mount_all', 1),
                        RC.replace('fstab.tulip --early', 'fstab.qcom --early'),
                        RC.replace('fstab.tulip --late', 'fstab.qcom --late'),
                        RC + '    mount_all /vendor/etc/fstab.tulip --late\n',
                        RC + '    mount_all /vendor/etc/fstab.qcom\n'):
            with self.subTest(rc=altered):
                self.write(INIT, altered)
                self.review(init_sha256=digest(altered))
                self.check('early/late')

    def test_optional_enforcing_and_matching_suffix(self):
        self.write(BOOT, COMMAND + ' androidboot.selinux=enforcing androidboot.fstab_suffix=tulip\n')
        rc = RC + 'service example /vendor/bin/example \\\n    -arg\n'
        self.write(INIT, rc)
        self.review(init_sha256=digest(rc))
        self.check()

    def test_ambiguous_init(self):
        for altered in (RC + '    # comment \\\n    mount_all /vendor/etc/fstab.qcom\n',
                        RC.replace('swapon_all /vendor/etc/fstab.tulip', 'swapon_all /vendor/etc/fstab.qcom'),
                        'import /vendor/etc/init/hw/init.target.rc\n' + RC,
                        'service example /vendor/bin/example \\\n' + RC,
                        RC + '    format /data\n'):
            with self.subTest(rc=altered):
                self.write(INIT, altered)
                self.review(init_sha256=digest(altered))
                self.check('vendor init')

    def test_missing_or_wrong_boot_selector(self):
        for command in (COMMAND.replace('androidboot.super_partition=system', ''),
                        COMMAND.replace('=system', '=vendor'), COMMAND.replace('=tulip', '=qcom'),
                        COMMAND.replace('c0c4000', 'c084000')):
            with self.subTest(command=command):
                self.write(BOOT, command)
                self.check('boot requires')

    def test_conflicting_boot_settings(self):
        for token in ('androidboot.super_partition=system', 'androidboot.hardware=qcom',
                      'androidboot.fstab_suffix=qcom', 'androidboot.selinux=permissive',
                      'enforcing=0', 'selinux=0', 'androidboot.veritymode=disabled', '--'):
            with self.subTest(token=token):
                self.write(BOOT, COMMAND + ' ' + token)
                self.check('boot setting')

    def test_ambiguous_staging(self):
        for name in ('odm/etc/fstab.tulip', 'vendor/etc/fstab.qcom',
                     'root/first_stage_ramdisk/fstab.tulip', 'bootconfig'):
            with self.subTest(name=name):
                self.write(name, 'synthetic')
                self.check('bootconfig' if name == 'bootconfig' else 'competing')
                (self.stage / name).unlink()

    def test_copies_must_match(self):
        self.write(RAM, '# difference\n' + FSTAB)
        self.check('copies differ')

    def test_identical_copies_differ_from_reference(self):
        for name in (RAM, VENDOR):
            self.write(name, FSTAB + '# different build\n')
        self.check('fstab_sha256')

    def test_identity_and_encryption_evidence(self):
        for key, wrong in [('vendor_fingerprint', FINGERPRINT.replace('123', '456')),
                           ('fileencryption', POLICY.replace('+emmc_optimized', '')),
                           ('metadata_encryption', 'aes-256-xts'), ('metadata_encryption', None),
                           ('keydirectory', '/metadata/vold/metadata_encryption'),
                           ('init_sha256', '0' * 64), ('fstab_sha256', 'invalid')]:
            with self.subTest(field=key, value=wrong):
                self.review(**{key: wrong})
                self.check(key)

    def test_missing_and_unknown_fields(self):
        for key in self.record:
            with self.subTest(key=key):
                incomplete = self.record.copy()
                del incomplete[key]
                self.evidence.write_text(json.dumps(incomplete))
                self.check('missing or unexpected')
                self.review(**{key: 'unknown'})
                self.check('unknown or mismatched')

    def test_unusable_record(self):
        for text, issue in [('[]', 'missing or unexpected'), ('{', 'malformed'),
                            ('{"fileencryption":"other",' + json.dumps(self.record)[1:], 'duplicate')]:
            with self.subTest(issue=issue):
                self.evidence.write_text(text)
                self.check(issue)
        self.evidence.unlink()
        self.check('build evidence missing')

    def test_wrong_vendor_identity(self):
        for text in (self.props.replace('device=tulip', 'device=other'), self.props * 2,
                     self.props.replace('/tulip:', '/other:'), 'ro.product.vendor.device=tulip'):
            with self.subTest(text=text):
                self.write(PROP, text)
                self.check('vendor')

    def test_required_inputs(self):
        for path, original in self.files.items():
            with self.subTest(path=path):
                (self.stage / path).unlink()
                self.check('missing')
                self.write(path, original)

    def test_ambiguous_fstab(self):
        for extra, issue in [('extra\n', 'malformed'), ('device /other ext4 ro wait', 'unexpected'),
                             ('\x00', 'unsupported text'), ('#' * 262145, 'oversized'),
                             (FSTAB.splitlines()[8], 'duplicate /data')]:
            with self.subTest(issue=issue):
                self.write(RAM, FSTAB + extra)
                self.check(issue)
        (self.stage / RAM).unlink()
        (self.stage / RAM).symlink_to(self.stage / VENDOR)
        self.check('regular file')


if __name__ == '__main__':
    unittest.main(verbosity=2)
