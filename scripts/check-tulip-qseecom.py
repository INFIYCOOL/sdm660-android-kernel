"""Check Tulip target-files text and the matching Android platform AID header offline."""
import argparse
from fnmatch import fnmatchcase
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

NODE = '/dev/qseecom'
VENDOR_RC = 'VENDOR/etc/ueventd.rc'
LABEL = 'u:object_r:tee_device:s0'


def rows(text):
    for line in text.splitlines():
        fields = line.partition('#')[0].split()
        if fields:
            yield fields


def check(package, header):
    names = set(package.namelist())
    if len(names) != len(package.infolist()):
        raise ValueError('Duplicate target-files member')

    def read(name):
        if name not in names or package.getinfo(name).file_size > 4 * 1024 * 1024:
            raise ValueError(f'Missing or oversized {name}')
        return package.read(name).decode()

    devices = {line.strip() for path in ('VENDOR/build.prop', 'VENDOR/etc/build.prop')
               if path in names for line in read(path).splitlines()
               if line.strip().startswith('ro.product.vendor.device=')}
    if devices != {'ro.product.vendor.device=tulip'}:
        raise ValueError('Expected Tulip vendor build.prop')

    # Limit this check to direct, canonical imports. Refuse ambiguous overrides
    # instead of guessing precedence, including legacy paths on pre-T launches.
    system = list(rows(read('SYSTEM/etc/ueventd.rc')))
    imports = [row[1:] for row in system if row[0] == 'import']
    if imports.count(['/vendor/etc/ueventd.rc']) != 1:
        raise ValueError('Expected one direct /vendor/etc/ueventd.rc import')
    files = {VENDOR_RC, 'VENDOR/ueventd.rc', 'ODM/ueventd.rc', 'ROOT/ueventd.tulip.rc'}
    for entry in imports:
        if len(entry) != 1 or not re.fullmatch(r'/(vendor|odm|system_ext|product)/etc/ueventd\.rc', entry[0]):
            raise ValueError(f'Unsupported ueventd import {entry}')
        files.add(entry[0].split('/')[1].upper() + '/etc/ueventd.rc')
    rules = [('SYSTEM/etc/ueventd.rc', row) for row in system if fnmatchcase(NODE, row[0])]
    for path in sorted(files & names):
        for row in rows(read(path)):
            if row[0] == 'import':
                raise ValueError(f'Unsupported nested import in {path}')
            if fnmatchcase(NODE, row[0]):
                rules.append((path, row))
    if rules != [(VENDOR_RC, [NODE, '0660', 'system', 'drmrpc'])]:
        raise ValueError(f'Expected only {VENDOR_RC} {NODE} 0660 system drmrpc, found {rules}')

    contexts = ('SYSTEM/etc/selinux/plat_file_contexts', 'VENDOR/etc/selinux/vendor_file_contexts',
                'ODM/etc/selinux/odm_file_contexts', 'PRODUCT/etc/selinux/product_file_contexts',
                'SYSTEM_EXT/etc/selinux/system_ext_file_contexts')
    labels = [row[1:] for path in contexts if path in names
              for row in rows(read(path)) if row[0] == NODE]
    if labels not in ([[LABEL]], [['-c', LABEL]]):
        raise ValueError(f'Expected one exact {NODE} mapping to {LABEL}, found {labels}')

    # Android generates the lowercase platform names from these definitions.
    header = re.sub(r'/\*.*?\*/|//[^\n]*', ' ', header, flags=re.S)
    for aid, number in (('AID_SYSTEM', '1000'), ('AID_DRMRPC', '1026')):
        values = [line.split()[2:] for line in header.splitlines()
                  if line.split()[:2] == ['#define', aid]]
        if values != [[number]]:
            raise ValueError(f'Expected Android {aid} {number}, found {values}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target_files', type=Path)
    parser.add_argument('android_filesystem_config', type=Path)
    args = parser.parse_args()
    try:
        with ZipFile(args.target_files) as package:
            check(package, args.android_filesystem_config.read_text())
    except (BadZipFile, OSError, ValueError) as exc:
        parser.exit(1, f'QSEECom check failed: {exc}\n')
    print('Tulip target-files rule, exact label entry and Android AID definitions verified.')
