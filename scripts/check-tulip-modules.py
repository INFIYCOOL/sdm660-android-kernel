#!/usr/bin/env python3
"""Check the Tulip Android vendor module payload against depmod and init."""
import argparse
from pathlib import Path, PurePosixPath
import re
import tarfile


def check(archive, device, *, dependency_map=None):
    names = (device / 'modules.all').read_text().split()
    if not names or len(names) != len(set(names)):
        raise ValueError('modules.all is empty or has duplicate names')
    early = (device / 'modules.early').read_text().split()
    if not early or len(set(early)) != len(early) or not set(early).issubset(names):
        raise ValueError('modules.early must list unique modules from modules.all')
    prefix = ['exec', '-', 'root', '--', '/system/bin/modprobe', '-a', '-d', '/vendor/lib/modules']
    commands = [s.split() for s in (device / 'init.modules.rc').read_text().splitlines()]
    loads = [s[len(prefix):] for s in commands if s[:len(prefix)] == prefix]
    if loads != [names]:
        raise ValueError('post-fs modprobe arguments do not match modules.all')
    with tarfile.open(archive, 'r:*') as t:
        indexes = [m for m in t if m.isfile() and re.fullmatch(r'(?:.*/)?lib/modules/[^/]+/modules\.dep', m.name)]
        if len(indexes) != 1:
            raise ValueError('expected one installed kernel release in modules.tar')
        index = indexes[0]
        root = PurePosixPath(index.name).parent
        deps = {}
        selected = {}
        for line in t.extractfile(index).read().decode().splitlines():
            path, required = line.split(':', 1)
            name = re.fullmatch(r'(.+)\.ko(?:\.(?:zst|xz|gz))?', PurePosixPath(path).name)
            if name and name[1] in names:
                if name[1] in selected:
                    raise ValueError(f'ambiguous module filename: {name[1]}')
                if not t.getmember(str(root / path)).isfile():
                    raise ValueError(f'not a module file: {path}')
                selected[name[1]] = path
                deps[path] = required.split()
        missing = set(names) - selected.keys()
        if missing:
            raise ValueError('missing modules: ' + ', '.join(sorted(missing)))
        for name, path in selected.items():
            for dependency in deps[path]:
                if dependency not in deps:
                    raise ValueError(f'{name} requires {dependency}, absent from modules.all')
        loaded = set()
        for name in early:
            path = selected[name]
            if not loaded.issuperset(deps[path]):
                raise ValueError(f'{name} needs earlier ramdisk dependencies in modules.early')
            loaded.add(path)
        if dependency_map is not None:
            by_path = {path: name for name, path in selected.items()}
            for name, path in selected.items():
                dependency_map[name] = {by_path[dep] for dep in deps[path]}
        return root.name, len(selected)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--device', type=Path, default=Path(__file__).resolve().parents[1] / 'android/device/generic/sdm660/tulip')
    args = parser.parse_args()
    try:
        release, count = check(args.archive, args.device)
    except (OSError, ValueError, KeyError, tarfile.TarError) as exc:
        parser.exit(1, f'Tulip module check: {exc}\n')
    print(f'{release}: all {count} Tulip vendor modules, their hard dependencies and init load list match')
