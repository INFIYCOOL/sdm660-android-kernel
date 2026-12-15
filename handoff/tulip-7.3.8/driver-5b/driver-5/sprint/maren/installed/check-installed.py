"""Verify a reviewed Tulip package and its packaged ext4 vendor image offline."""
import argparse
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import re
import runpy
import stat
import subprocess
import sys
import tempfile
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
product = runpy.run_path(str(HERE.parent / 'package/check-package.py'))
image = runpy.run_path(str(HERE.parent / 'check-image.py'))
preflight = product['preflight']
storage = product['storage']
binaries = product['binaries']
manifest = product['manifest']
Blocked = preflight['Blocked']


def executable(raw, member):
    path = member.removeprefix('VENDOR')
    result = subprocess.run(['debugfs', '-R', 'stat ' + path, raw], check=True,
                            capture_output=True, env={**os.environ, 'LC_ALL': 'C'})
    mode = re.search(rb'\bMode:\s+([0-7]{3,5})\b', result.stdout)
    if (any(not line.startswith(b'debugfs ') for line in result.stderr.splitlines()) or
            not mode or not int(mode[1], 8) & 0o111):
        raise Blocked('vendor image HAL execute permission missing or unknown')


def verify_vendor(package, args, work):
    names = set(package.namelist())
    if 'IMAGES/vendor.img' not in names:
        raise Blocked('missing IMAGES/vendor.img')
    if image['POLICY'] not in names:
        raise Blocked('missing vendor precompiled policy')
    if names.intersection({'ODM/etc/selinux/precompiled_sepolicy',
                           'VENDOR/odm/etc/selinux/precompiled_sepolicy'}):
        raise Blocked('competing ODM precompiled policy requires selection review')
    required = {'IMAGES/vendor.img', image['POLICY'], 'SYSTEM/etc/ueventd.rc',
                'VENDOR/etc/ueventd.rc', *image['CONTEXTS']}
    for name in required & names:
        info = package.getinfo(name)
        if stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG) or not info.file_size:
            raise Blocked('invalid image, rule, contexts or policy member')

    # Use a single checked copy of the AID definitions, including for the
    # branch's repository-level scripts/check-tulip-qseecom.py.
    header = work / 'ids.h'
    header.write_bytes(storage['read'](args.header, 'platform AID header').encode('ascii'))
    options = argparse.Namespace(header=header, checkfc=args.checkfc, libselinux=args.libselinux)
    # The standalone helper prints partial progress. Report only a joint result.
    try:
        with redirect_stdout(StringIO()):
            image['verify'](package, options, work)
    except ValueError:
        raise Blocked('invalid QSEECom rule, label or platform AID definitions') from None

    # Reuse the image already materialized by verify, including sparse expansion.
    raw = work / 'vendor.raw'
    if not raw.exists():
        raw = work / 'vendor.img'
    members = {member for member in preflight['STAGED'].values() if member.startswith('VENDOR/')}
    members.update(binaries['MEMBERS'].values())
    for name in names:
        if name.startswith('VENDOR/') and (manifest['MANIFEST'].fullmatch(name) or
                                           binaries['services']['INIT'].fullmatch(name)):
            members.add(name)
    for member in sorted(members):
        # debugfs -R parses its own command string. Accept only ordinary paths.
        if not re.fullmatch(r'VENDOR/[a-zA-Z0-9_./@+-]+', member):
            raise Blocked('unsupported vendor image path')
        try:
            image['compare'](package, raw, member)
        except image['Blocked'] as exc:
            # Keep dynamic archive names out of the external diagnostic.
            if member not in preflight['STAGED'].values() and member not in binaries['MEMBERS'].values():
                raise Blocked('missing or mismatched vendor init or VINTF member') from None
            raise exc
        if member in binaries['MEMBERS'].values():
            executable(raw, member)
    image['compare'](package, raw, 'VENDOR/odm/etc/selinux/precompiled_sepolicy', optional=True)


def check(args):
    index = preflight['review'](args.review)
    target = args.target_files
    if not stat.S_ISREG(target.lstat().st_mode):
        raise Blocked('expected regular target-files ZIP')
    with tempfile.TemporaryDirectory(dir=HERE) as tmp, target.open('rb') as stream:
        work = Path(tmp)
        storage_copy = preflight['pinned_record'](args.storage, 'storage', index, work)
        binary_copy = preflight['pinned_record'](args.binaries, 'binaries', index, work)
        record = binaries['expectations'](binary_copy)
        before = preflight['identity'](stream)
        if preflight['archive_digest'](stream) != index['target_files_sha256']:
            raise Blocked('target-files ZIP differs from reviewed build')
        stream.seek(0)
        with ZipFile(stream) as package:
            binaries['check'](package, record)  # Includes service and ZIP membership checks.
            manifest['check'](package)
            stage = work / 'stage'
            product['stage_storage'](package, stage)
            snapshot = work / 'snapshot'
            preflight['bind_stage'](package, stage, snapshot)
            storage['check'](snapshot, storage_copy)
            verify_vendor(package, args, work)
        if (preflight['identity'](stream) != before or
                not os.path.samestat(target.lstat(), os.fstat(stream.fileno()))):
            raise Blocked('target-files changed during preflight')


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('target_files', 'storage', 'binaries', 'review', 'header'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--checkfc', default='checkfc')
    parser.add_argument('--libselinux', default='libselinux.so.1')
    args = parser.parse_args()
    try:
        check(args)
    except (Blocked, storage['Blocked'], binaries['Blocked'], manifest['Blocked'], image['Blocked']) as exc:
        parser.exit(1, f'BLOCKED — {exc}\n')
    except Exception:
        parser.exit(1, 'BLOCKED — unreadable product input, image or host tool failure\n')
    print('PASS — reviewed target-files, selected vendor image files, QSEECom label and checkfc agree.')
    print('Installed identity, active policy, enforcement and HAL access remain unverified.')


if __name__ == '__main__':
    main()
