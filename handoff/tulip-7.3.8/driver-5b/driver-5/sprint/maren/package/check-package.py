"""Run the Tulip product preflight directly on reviewed target-files."""
import os
from pathlib import Path
import runpy
import stat
import sys
import tempfile
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
preflight = runpy.run_path(str(HERE.parent / 'preflight' / 'check-preflight.py'))
storage = preflight['storage']
binaries = preflight['binaries']
manifest = preflight['manifest']
Blocked = preflight['Blocked']


def stage_storage(package, stage):
    # The service checker has already rejected duplicate and noncanonical paths.
    preflight['check_layout'](package)
    for relative, member in preflight['STAGED'].items():
        try:
            info = package.getinfo(member)
        except KeyError:
            raise Blocked(f'missing {member}') from None
        if (stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)
                or not 0 < info.file_size <= 262144):
            raise Blocked(f'unsupported or oversized {member}')
        data = package.read(info)
        if len(data) != info.file_size:
            raise Blocked(f'incomplete {member}')
        # Destinations come exclusively from the preflight's fixed mapping.
        output = stage / relative
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open('xb') as dest:
            dest.write(data)


def check(target, storage_path, binary_path, index_path):
    index = preflight['review'](index_path)
    if not stat.S_ISREG(target.lstat().st_mode):
        raise Blocked('expected regular target-files ZIP')
    with tempfile.TemporaryDirectory(dir=HERE) as tmp, target.open('rb') as stream:
        folder = Path(tmp)
        storage_copy = preflight['pinned_record'](storage_path, 'storage', index, folder)
        binary_copy = preflight['pinned_record'](binary_path, 'binaries', index, folder)
        record = binaries['expectations'](binary_copy)
        before = preflight['identity'](stream)
        if preflight['archive_digest'](stream) != index['target_files_sha256']:
            raise Blocked('target-files ZIP differs from reviewed build')
        stream.seek(0)
        with ZipFile(stream) as package:
            binaries['check'](package, record)  # Includes the service declarations.
            manifest['check'](package)
            stage = folder / 'stage'
            stage_storage(package, stage)
            # Keep the original byte comparison and storage policy checks.
            snapshot = folder / 'snapshot'
            preflight['bind_stage'](package, stage, snapshot)
            storage['check'](snapshot, storage_copy)
        if (preflight['identity'](stream) != before or
                not os.path.samestat(target.lstat(), os.fstat(stream.fileno()))):
            raise Blocked('target-files changed during preflight')


def main(args):
    if len(args) != 4:
        print('Usage: check-package.py TARGET_FILES.zip STORAGE.json BINARIES.json REVIEW.json',
              file=sys.stderr)
        return 2
    try:
        check(*map(Path, args))
    except (Blocked, storage['Blocked'], binaries['Blocked'], manifest['Blocked']) as error:
        print(f'BLOCKED — {error}', file=sys.stderr)
        return 1
    except Exception:
        print('BLOCKED — unreadable package, review input or temporary workspace', file=sys.stderr)
        return 1
    print('PASS — reviewed target-files match Tulip storage, services, HAL binaries and VINTF.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
