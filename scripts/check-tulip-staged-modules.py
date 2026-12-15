#!/usr/bin/env python3
"""Bind Tulip target-files module staging to a package-tulip-prebuilt ZIP.

Checks the two flat Android module trees without extracting files, running
modules, or needing a partition layout. Supply --prebuilt-sha256 to pin the
input independently. Packed images and signature trust need separate checks.
"""
import argparse
from collections import Counter
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import runpy
import stat
import struct
from zipfile import BadZipFile, ZipFile
import zlib


ROOT = Path(__file__).resolve().parents[1]
BOOT = runpy.run_path(str(ROOT / 'scripts/verify-tulip-retrofit-boot.py'))
PACKAGE = BOOT['PACKAGE']
DEVICE = PACKAGE['STAGE']['DEVICE']
PREFIX = PACKAGE['PREFIX']
CHECK_INDEX = runpy.run_path(str(ROOT / 'tests/qemu/tulip_demo.py'))['check_module_index']
VENDOR = 'VENDOR/lib/modules/'
EARLY = 'BOOT/RAMDISK/lib/modules/'
INIT = 'VENDOR/etc/init/init.modules.rc'
INDEXES = ('modules.load', 'modules.dep', 'modules.alias', 'modules.softdep')
VERMAGIC = b'7.3.8-sdm660+ SMP preempt mod_unload modversions aarch64'
TRAILER = b'~Module signature appended~\n'
MIB = 1 << 20


def module_info(data, driver):
    """Read only the ELF64 .modinfo section, never strings in debug data."""
    if len(data) < 64 or data[:7] != b'\x7fELF\x02\x01\x01' or struct.unpack_from('<HHI', data, 16) != (1, 183, 1):
        raise ValueError(f'{driver} is not an ARM64 relocatable ELF')
    if not data.endswith(TRAILER):
        raise ValueError(f'{driver} lacks module signature trailer')
    end = len(data) - len(TRAILER) - 12
    sig_size = struct.unpack_from('>I', data, end + 8)[0]
    if data[end:end + 8] != b'\0\0\x02' + bytes(5) or not 0 < sig_size <= end - 64:
        raise ValueError(f'{driver} has invalid module signature framing')
    end -= sig_size
    offset, = struct.unpack_from('<Q', data, 40)
    width, count, strings = struct.unpack_from('<HHH', data, 58)
    if width != 64 or not 0 < strings < count or offset < 64 or offset + count * width > end:
        raise ValueError(f'{driver} has invalid ELF sections')

    def section(i):
        return struct.unpack_from('<II16xQQ', data, offset + i * width)

    _, kind, start, size = section(strings)
    if kind != 3 or start + size > end:
        raise ValueError(f'{driver} has invalid section names')
    info = None
    for i in range(count):
        name, kind, pos, length = section(i)
        if not data.startswith(b'.modinfo\0', start + name, start + size):
            continue
        if info is not None or kind != 1 or pos + length > end or not 0 < length <= MIB:
            raise ValueError(f'{driver} has invalid .modinfo')
        info = data[pos:pos + length]
    if not info or not info.endswith(b'\0'):
        raise ValueError(f'{driver} lacks .modinfo')
    fields = info.split(b'\0')

    def values(key):
        return [field[len(key):] for field in fields if field.startswith(key)]

    name = driver.replace('-', '_').encode('ascii')
    if values(b'name=') != [name] or values(b'vermagic=') != [VERMAGIC]:
        raise ValueError(f'{driver} has wrong name or vermagic')
    deps = values(b'depends=')
    if len(deps) != 1:
        raise ValueError(f'{driver} has ambiguous dependencies')
    aliases = [b'alias ' + alias + b' ' + name for alias in values(b'alias=')]
    softdeps = [b'softdep ' + name + b' ' + rule for rule in values(b'softdep=')]
    return deps[0].decode('ascii').split(',') if deps[0] else [], aliases, softdeps


def dependencies(modules, early):
    # Kbuild records direct dependencies. Android modules.dep lists their closure.
    canonical = {name.replace('-', '_'): name for name in modules}
    if len(canonical) != len(modules):
        raise ValueError('ambiguous canonical module names')
    closure = {}
    visiting = set()

    def visit(driver):
        if driver in visiting:
            raise ValueError(f'cyclic dependency for {driver}')
        if driver not in closure:
            visiting.add(driver)
            needed = set()
            for name in modules[driver][0]:
                dep = canonical.get(name.replace('-', '_'))
                if dep is None:
                    raise ValueError(f'{driver} dependency absent from modules.all')
                needed.add(dep)
                needed.update(visit(dep))
            visiting.remove(driver)
            closure[driver] = needed
        return closure[driver]

    for name in modules:
        visit(name)
    loaded = set()
    for name in early:
        if not closure[name] <= loaded:
            raise ValueError(f'{name} requires earlier modules.early dependencies')
        loaded.add(name)
    return closure


def check_prebuilt(prebuilt, names):
    expected = {PREFIX + 'modules/' + n + '.ko' for n in names}
    expected.update(PREFIX + n for n in ('Image.gz', *PACKAGE['PANELS']))
    expected.add('build-info/' + PACKAGE['CONFIG'])
    if set(prebuilt.namelist()) != expected | {'SHA256SUMS'}:
        raise ValueError('unexpected or missing prebuilt payload')
    sums = {}
    for line in BOOT['member'](prebuilt, 'SHA256SUMS').decode('ascii').splitlines():
        digest, sep, path = line.partition('  ')
        if not sep or path in sums or not re.fullmatch('[0-9a-f]{64}', digest):
            raise ValueError('ambiguous prebuilt SHA256SUMS')
        sums[path] = digest
    if sums.keys() != expected:
        raise ValueError('incomplete or unexpected prebuilt SHA256SUMS')
    modules = {}
    for path in sorted(expected):
        data = BOOT['member'](prebuilt, path, 64 * MIB)
        if hashlib.sha256(data).hexdigest() != sums[path]:
            raise ValueError('prebuilt payload differs from SHA256SUMS')
        if path.endswith('.ko'):
            driver = PurePosixPath(path).stem
            modules[driver] = module_info(data, driver)
    return sums, modules


def check_inventory(target, trees):
    required = {INIT}
    for root, names, _ in trees:
        required.update(root + n + '.ko' for n in names)
        required.update(root + n for n in INDEXES)
    parents = {str(p) for path in required for p in PurePosixPath(path).parents}
    for entry in target.infolist():
        path = entry.filename.removesuffix('/')
        kind = stat.S_IFMT(entry.external_attr >> 16)
        if path in parents:
            if not entry.is_dir() or kind not in (0, stat.S_IFDIR):
                raise ValueError('ambiguous module ZIP parent')
        elif path in required:
            if entry.is_dir() or kind not in (0, stat.S_IFREG) or entry.flag_bits & 1:
                raise ValueError('expected regular staged module inputs')
        elif (path.startswith((VENDOR, EARLY, INIT + '/', 'VENDOR_DLKM/', 'ODM_DLKM/', 'SYSTEM_DLKM/'))
              or re.fullmatch(r'IMAGES/(vendor|system|odm)_dlkm\.img', path)
              or re.search(r'/lib/modules(?:/|$)|\.ko(?:\.(?:gz|xz|zst))?$|/init\.modules\.rc$', path)):
            raise ValueError('unexpected or competing module location in target-files')
    missing = required - target.NameToInfo.keys()
    if missing:
        raise ValueError(f'missing {min(missing)}')


def check_indexes(target, root, names, mount, modules, deps):
    indexes = {}
    for name in INDEXES:
        entry = target.getinfo(root + name)
        if entry.file_size > 4 * MIB:
            raise ValueError(f'oversized {name}')
        indexes[name] = target.read(entry)
    CHECK_INDEX(indexes.get, names, mount, deps)
    # depmod can reorder independent records. Preserve duplicates and ignore
    # only the comments and empty lines that libmodprobe skips.
    for field, key in ((1, 'modules.alias'), (2, 'modules.softdep')):
        expected = Counter(row for name in names for row in modules[name][field])
        actual = Counter(row for row in indexes[key].split(b'\n') if row and not row.startswith(b'#'))
        if actual != expected:
            raise ValueError(f'{root}{key} differs from prebuilt module metadata')


def verify(target, prebuilt):
    """Accept already-open ZIPs so other offline checks can share the inputs."""
    BOOT['check_paths'](target)
    BOOT['check_paths'](prebuilt)
    names = (DEVICE / 'modules.all').read_text().split()
    early = (DEVICE / 'modules.early').read_text().split()
    if (not names or len(set(names)) != len(names) or not early or len(set(early)) != len(early)
            or not set(early) <= set(names)):
        raise ValueError('invalid Tulip module lists')
    trees = [(VENDOR, names, '/vendor'), (EARLY, early, '')]
    check_inventory(target, trees)
    if BOOT['member'](target, INIT) != (DEVICE / 'init.modules.rc').read_bytes():
        raise ValueError('staged init.modules.rc differs from Tulip product')
    sums, modules = check_prebuilt(prebuilt, names)
    deps = dependencies(modules, early)
    for root, drivers, mount in trees:
        for driver in drivers:
            name = driver + '.ko'
            data = BOOT['member'](target, root + name, 64 * MIB)
            if hashlib.sha256(data).hexdigest() != sums[PREFIX + 'modules/' + name]:
                raise ValueError(f'{root}{name} differs from prebuilt')
        check_indexes(target, root, drivers, mount, modules, deps)
    return len(names), len(early)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('target_files', type=Path)
    parser.add_argument('prebuilt_zip', type=Path)
    parser.add_argument('--prebuilt-sha256', help='independently reviewed SHA-256 of the prebuilt ZIP')
    args = parser.parse_args()
    try:
        paths = (args.target_files, args.prebuilt_zip)
        before = [p.lstat() for p in paths]
        if not all(stat.S_ISREG(s.st_mode) for s in before):
            raise ValueError('expected regular ZIP files')
        with paths[0].open('rb') as target, paths[1].open('rb') as prebuilt:
            digest = hashlib.file_digest(prebuilt, 'sha256').hexdigest()
            if args.prebuilt_sha256 is not None and digest != args.prebuilt_sha256:
                raise ValueError('prebuilt ZIP differs from reviewed SHA-256')
            prebuilt.seek(0)
            with ZipFile(target) as product, ZipFile(prebuilt) as inputs:
                vendor, early = verify(product, inputs)
            for path, original, stream in zip(paths, before, (target, prebuilt)):
                current = os.fstat(stream.fileno())
                if (not os.path.samestat(original, current) or not os.path.samestat(current, path.lstat())
                        or original.st_ctime_ns != current.st_ctime_ns):
                    raise ValueError('ZIP changed during verification')
    except (OSError, ValueError, BadZipFile, EOFError, NotImplementedError, struct.error, zlib.error) as exc:
        parser.exit(1, f'BLOCKED — {exc}\n')
    print(f'PASS — {vendor} staged vendor and {early} early modules, indexes and init.modules.rc agree. '
          f'Prebuilt SHA-256 {digest}. Packed images and runtime loading remain unverified.')


if __name__ == '__main__':
    main()
