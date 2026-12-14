"""Check one reviewed Tulip target-files build against its staged storage inputs."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import runpy
import stat
import sys
import tempfile
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
storage = runpy.run_path(str(HERE.parent / 'check-retrofit.py'))
binaries = runpy.run_path(str(HERE.parent / 'check-hal-binaries.py'))
manifest = runpy.run_path(str(HERE.parent / 'check-vintf.py'))
STAGED = {
    'cmdline': 'BOOT/cmdline',
    'root/fstab.tulip': 'BOOT/RAMDISK/fstab.tulip',
    'vendor/etc/fstab.tulip': 'VENDOR/etc/fstab.tulip',
    'vendor/etc/init/hw/init.tulip.rc': 'VENDOR/etc/init/hw/init.tulip.rc',
    'vendor/build.prop': 'VENDOR/build.prop',
}


class Blocked(Exception):
    pass


def review(path):
    try:
        data = storage['read'](path, 'review index')
        index = json.loads(data, object_pairs_hook=storage['unique_fields'])
    except (ValueError, RecursionError):
        raise Blocked('malformed review index') from None
    keys = {'target_files_sha256', 'storage_sha256', 'binaries_sha256'}
    if (not isinstance(index, dict) or set(index) != keys or
            any(not isinstance(v, str) or not re.fullmatch('[0-9a-f]{64}', v)
                for v in index.values())):
        raise Blocked('expected three SHA-256 values in review index')
    return index


def pinned_record(path, name, index, folder):
    data = storage['read'](path, name + ' record').encode('ascii')
    if hashlib.sha256(data).hexdigest() != index[name + '_sha256']:
        raise Blocked(name + ' record differs from reviewed build')
    copy = folder / (name + '.json')
    copy.write_bytes(data)
    return copy


def archive_digest(stream):
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b''):
        digest.update(block)
    return digest.hexdigest()


def identity(stream):
    info = os.fstat(stream.fileno())
    return info.st_size, info.st_mtime_ns, info.st_ctime_ns


def check_layout(package):
    # Restrict selection to the generic, single-ramdisk product. Reject
    # alternatives even when they were omitted from the supplied stage.
    roots = {'BOOT', 'ROOT', 'VENDOR_BOOT', 'INIT_BOOT', 'VENDOR', 'ODM', 'SYSTEM'}
    parents = {str(p) for name in STAGED.values() for p in PurePosixPath(name).parents}
    for entry in package.infolist():
        name = entry.filename.removesuffix('/')
        path = PurePosixPath(name)
        if name in parents and (not entry.is_dir() or
                stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFDIR)):
            raise Blocked('ambiguous ZIP parent of storage input')
        if any(entry.filename.startswith(member + '/') for member in STAGED.values()):
            raise Blocked('storage file is also a directory')
        if name in STAGED.values() or not path.parts or path.parts[0] not in roots:
            continue
        if (path.name.startswith('fstab.') or path.name in ('cmdline', 'bootconfig', 'init.tulip.rc')
                or name == 'VENDOR/etc/build.prop'):
            raise Blocked('competing storage or boot selection in ZIP')


def bind_stage(package, stage, folder):
    storage['check_selection'](stage)
    check_layout(package)
    for relative, member in STAGED.items():
        try:
            info = package.getinfo(member)
        except KeyError:
            raise Blocked(f'missing {member}') from None
        if (stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)
                or not 0 < info.file_size <= 262144):
            raise Blocked(f'unsupported or oversized {member}')
        data = storage['read'](stage / relative, relative).encode('ascii')
        if len(data) != info.file_size or data != package.read(info):
            raise Blocked(f'stage differs from {member}')
        # Use fixed paths and the bytes already compared. Do not reopen stage
        # files or extract names supplied by the archive.
        copy = folder / relative
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(data)


def check(target, stage, storage_path, binary_path, index_path):
    index = review(index_path)
    if not stat.S_ISREG(target.lstat().st_mode):
        raise Blocked('expected regular target-files ZIP')
    with tempfile.TemporaryDirectory(dir=HERE) as tmp, target.open('rb') as stream:
        folder = Path(tmp)
        storage_copy = pinned_record(storage_path, 'storage', index, folder)
        binary_copy = pinned_record(binary_path, 'binaries', index, folder)
        record = binaries['expectations'](binary_copy)
        before = identity(stream)
        if archive_digest(stream) != index['target_files_sha256']:
            raise Blocked('target-files ZIP differs from reviewed build')
        stream.seek(0)
        with ZipFile(stream) as package:
            # The binary checker checks the init declarations and ZIP membership
            # before checking either executable. All checks share this archive.
            binaries['check'](package, record)
            manifest['check'](package)
            snapshot = folder / 'stage'
            bind_stage(package, stage, snapshot)
            storage['check'](snapshot, storage_copy)
            # Both checkers have matched their record to the same build.prop.
        if identity(stream) != before:
            raise Blocked('target-files changed during preflight')


def main(args):
    if len(args) != 5:
        print('Usage: check-preflight.py TARGET_FILES.zip STAGE STORAGE.json BINARIES.json REVIEW.json',
              file=sys.stderr)
        return 2
    try:
        check(*map(Path, args))
    except (Blocked, storage['Blocked'], binaries['Blocked'], manifest['Blocked']) as exc:
        print(f'BLOCKED — {exc}', file=sys.stderr)
        return 1
    except Exception:
        print('BLOCKED — unreadable or malformed preflight input', file=sys.stderr)
        return 1
    print('PASS — one reviewed ZIP matches staged storage, service declarations, HAL binaries and VINTF. '
          'Provenance and runtime behavior remain unknown.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
