"""Offline input check for the generic Tulip five-volume retrofit product."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import sys


class Blocked(Exception):
    pass


def read(path, label):
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise Blocked(f'{label} must be a regular file')
        with path.open('rb') as source:
            raw = source.read(262145)
    except OSError:
        raise Blocked(f'{label} missing or unreadable') from None
    if len(raw) > 262144 or not re.fullmatch(rb'[\t\n -~]+', raw):
        raise Blocked(f'{label} empty, oversized or unsupported text')
    return raw.decode('ascii')


def lines(text):
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith('#'):
            yield line


LOGICAL = ('system', 'system_ext', 'product', 'vendor', 'odm')
FBE = 'aes-256-xts:aes-256-cts:v2+emmc_optimized'
COMMON = 'noatime,nosuid,nodev,discard'
F2FS = COMMON + ',background_gc=off,inline_xattr,fsync_mode=nobarrier'
PROFILE = {'/' + name: (name, 'ext4', 'ro,barrier=1', 'wait,logical,first_stage_mount')
           for name in LOGICAL}
PROFILE.update({
    '/metadata': ('/dev/block/by-name/logdump', 'ext4', COMMON, 'wait,first_stage_mount'),
    '/cache': ('/dev/block/by-name/cache', 'f2fs', F2FS, 'wait'),
    '/data': ('/dev/block/by-name/userdata', 'f2fs', F2FS,
              f'latemount,wait,fileencryption={FBE},quota'),
    'auto': ('/devices/platform/soc@0/c084000.mmc/mmc_host/mmc*', 'auto',
             'defaults', 'voldmanaged=sdcard1:auto'),
})


def check_fstab(text, label):
    seen = set()
    for line in lines(text):
        fields = line.split()
        if len(fields) != 5:
            raise Blocked(f'{label} malformed fstab row')
        src, mount, fs, options, flags = fields
        if mount not in PROFILE:
            raise Blocked(f'{label} unexpected mount')
        if mount in seen:
            raise Blocked(f'{label} duplicate {mount}')
        seen.add(mount)
        if mount[1:] in LOGICAL and src.startswith('/dev/'):
            raise Blocked(f'{label} physical or direct device selected for {mount}')
        if 'formattable' in flags.split(','):
            raise Blocked(f'{label} destructive formattable flag on {mount}')
        if (src, fs, options, flags) != PROFILE[mount]:
            raise Blocked(f'{label} incompatible {mount} source, filesystem or flags')
    for mount in PROFILE:
        if mount not in seen:
            raise Blocked(f'{label} missing {mount}')


def check_init(text):
    mounts = []
    section = None
    # Only the generic service declaration uses a line continuation. Never
    # join comments or storage commands across physical lines.
    physical = iter(text.splitlines())
    for raw in physical:
        line = raw.strip()
        if not line:
            continue
        if line.startswith('service ') and raw.endswith(' \\'):
            argument = next(physical, '').strip()
            if not argument.startswith('-'):
                raise Blocked('ambiguous vendor init service continuation')
            line = line[:-1] + argument
        if '\\' in line:
            raise Blocked('unsupported vendor init continuation')
        if line.startswith('#'):
            continue
        if '"' in line or "'" in line:
            raise Blocked('unsupported vendor init syntax')
        words = line.split()
        if words[0] == 'import' and words[1:] != ['/vendor/etc/init/hw/init.tulip.usb.rc']:
            raise Blocked('unexpected vendor init import')
        if words[0] in ('on', 'service', 'import'):
            section = words
        if words[0] == 'mount_all':
            mounts.append((section, words[1:]))
        if words[0] == 'swapon_all' and words[1:] != ['/vendor/etc/fstab.tulip']:
            raise Blocked('unexpected vendor init swap selection')
        if words[0] in ('mount', 'umount', 'format', 'installkey', 'exec', 'exec_background'):
            raise Blocked('unexpected vendor init storage command')
    if mounts != [(['on', 'fs'], ['/vendor/etc/fstab.tulip', '--early']),
                  (['on', 'late-fs'], ['/vendor/etc/fstab.tulip', '--late'])]:
        raise Blocked('vendor init early/late fstab selection missing or ambiguous')


def check_boot(text):
    required = {'androidboot.hardware=tulip', 'androidboot.super_partition=system',
                'androidboot.boot_devices=soc@0/c0c4000.mmc'}
    optional = {'console=tty0', 'androidboot.console=ttyMSM0', 'no_console_suspend',
                'firmware_class.path=/vendor/firmware/', 'init=/init', 'printk.devkmsg=on',
                'deferred_probe_timeout=30', 'androidboot.fstab_suffix=tulip',
                'androidboot.selinux=enforcing', 'selinux=1', 'enforcing=1'}
    tokens = text.split()
    keys = [token.partition('=')[0] for token in tokens]
    if len(text.splitlines()) != 1 or len(keys) != len(set(keys)):
        raise Blocked('ambiguous boot settings')
    if not required.issubset(tokens):
        raise Blocked('boot requires Tulip hardware, eMMC boot device and system super partition')
    if set(tokens) - required - optional:
        raise Blocked('unsupported or conflicting boot setting')


def fingerprint(text):
    props = {}
    for line in lines(text):
        key, sep, value = line.partition('=')
        key = key.strip()
        if not sep or not re.fullmatch(r'[A-Za-z0-9_.-]+', key) or key in props:
            raise Blocked('ambiguous vendor properties')
        props[key] = value.strip()
    fp = props.get('ro.vendor.build.fingerprint', '')
    if (props.get('ro.product.vendor.device') != 'tulip' or
            not re.fullmatch(r'[\w.-]+/[\w.-]+/tulip:[\w.-]+/[\w.-]+/[\w.-]+:'
                             r'(?:user|userdebug|eng)/[\w.,-]+', fp)):
        raise Blocked('missing or incompatible Tulip vendor identity')
    return fp


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Blocked('duplicate evidence field')
        result[key] = value
    return result


def check_record(text, fp, fstab, init):
    try:
        record = json.loads(text, object_pairs_hook=unique_fields)
    except (ValueError, RecursionError):
        raise Blocked('malformed build evidence') from None
    expected = {
        'vendor_fingerprint': fp,
        'fstab_sha256': hashlib.sha256(fstab.encode('ascii')).hexdigest(),
        'init_sha256': hashlib.sha256(init.encode('ascii')).hexdigest(),
        'fileencryption': FBE,
        'metadata_encryption': 'absent',
        'keydirectory': 'absent',
    }
    if not isinstance(record, dict) or record.keys() != expected.keys():
        raise Blocked('missing or unexpected build evidence fields')
    for key, value in expected.items():
        if record[key] != value:
            raise Blocked(f'{key} evidence unknown or mismatched')


def check_selection(stage):
    # Inspect the known competing locations without following staged directory links.
    if not stat.S_ISDIR(stage.lstat().st_mode):
        raise Blocked('ambiguous staging directory')
    directories = ('root', 'vendor', 'vendor/etc', 'vendor/etc/init', 'vendor/etc/init/hw',
                   'root/first_stage_ramdisk', 'root/odm', 'root/odm/etc', 'root/vendor',
                   'root/vendor/etc', 'odm', 'odm/etc', 'vendor/odm', 'vendor/odm/etc',
                   'system', 'system/etc')
    for name in directories:
        directory = stage / name
        try:
            mode = directory.lstat().st_mode
        except FileNotFoundError:
            continue
        if not stat.S_ISDIR(mode):
            raise Blocked('ambiguous staged directory')
        for path in directory.iterdir():
            if (path.name.startswith('fstab.') and
                    path.relative_to(stage).as_posix() not in ('root/fstab.tulip', 'vendor/etc/fstab.tulip')):
                raise Blocked('competing staged fstab')
    if any(p.name == 'bootconfig' for p in stage.iterdir()):
        raise Blocked('separate bootconfig requires review')


def check(stage, evidence):
    check_selection(stage)
    ramdisk = read(stage / 'root/fstab.tulip', 'ramdisk fstab')
    vendor = read(stage / 'vendor/etc/fstab.tulip', 'vendor fstab')
    check_fstab(ramdisk, 'ramdisk')
    check_fstab(vendor, 'vendor')
    if ramdisk != vendor:
        raise Blocked('ramdisk and vendor copies differ')
    check_boot(read(stage / 'cmdline', 'boot command line'))
    init = read(stage / 'vendor/etc/init/hw/init.tulip.rc', 'vendor init')
    check_init(init)
    fp = fingerprint(read(stage / 'vendor/build.prop', 'vendor properties'))
    check_record(read(evidence, 'build evidence'), fp, ramdisk, init)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', type=Path, help='selected product inputs (see RETROFIT.md)')
    parser.add_argument('evidence', type=Path, help='independently reviewed build JSON')
    args = parser.parse_args()
    try:
        check(args.stage, args.evidence)
    except Blocked as error:
        print(f'BLOCKED: {error}', file=sys.stderr)
        return 1
    except OSError:
        print('BLOCKED: staging directory missing or unreadable', file=sys.stderr)
        return 1
    print('PASS: staged Tulip storage profile agrees with supplied build record. '
          'Provenance, LP extents, AVB, runtime enforcement and data access remain unknown.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
