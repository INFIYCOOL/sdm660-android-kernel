#!/usr/bin/env python3
"""Compare a Tulip retrofit target-files ZIP with its panel-specific kernel prebuilt ZIP.

Checks the packed v0 boot image and declared A-only dynamic partition sizes.
Physical capacities, LP extents, vendor contents, AVB and provenance need separate checks.
"""
import argparse
import hashlib
from pathlib import Path, PurePosixPath
import re
import runpy
import shlex
import stat
import struct
import zlib
from zipfile import BadZipFile, ZipFile


ROOT = Path(__file__).resolve().parents[1]
PREFLIGHT = runpy.run_path(str(ROOT / 'handoff/tulip-7.3.8/driver-5b/driver-5/sprint/maren/preflight/check-preflight.py'))
STORAGE = PREFLIGHT['storage']
BOOT = runpy.run_path(str(ROOT / 'scripts/verify-bootimg.py'))
PACKAGE = runpy.run_path(str(ROOT / 'scripts/package-tulip-prebuilt.py'))
PANELS = dict(zip(('tianma', 'shenchao'), PACKAGE['PANELS'], strict=True))
MIB = 1 << 20
BOOT_LIMIT = 64 * MIB
MISC = 'META/misc_info.txt'
DYNAMIC = 'META/dynamic_partitions_info.txt'


def check_paths(archive):
    seen = set()
    for entry in archive.infolist():
        name = entry.filename.removesuffix('/')
        path = PurePosixPath(name)
        if (not path.parts or path.is_absolute() or '..' in path.parts or '\\' in name
                or str(path) != name or name in seen or entry.orig_filename != entry.filename):
            raise ValueError('ambiguous ZIP member names')
        seen.add(name)


def regular(archive, name, limit=None):
    try:
        info = archive.getinfo(name)
    except KeyError:
        raise ValueError(f'missing {name}') from None
    if (stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)
            or info.flag_bits & 1 or not info.file_size or (limit and info.file_size > limit)):
        raise ValueError(f'unsupported or oversized {name}')
    for parent in PurePosixPath(name).parents:
        if str(parent) in archive.NameToInfo:
            raise ValueError(f'ambiguous ZIP parent of {name}')
    return info


def member(archive, name, limit=MIB):
    info = regular(archive, name, limit)
    data = archive.read(info)
    if len(data) != info.file_size:
        raise ValueError(f'incomplete {name}')
    return data


def expected_kernel(prebuilt, panel):
    sums = {}
    for line in member(prebuilt, 'SHA256SUMS').decode('ascii').splitlines():
        digest, sep, name = line.partition('  ')
        if not sep or not re.fullmatch('[0-9a-f]{64}', digest) or not name or name in sums:
            raise ValueError('ambiguous prebuilt SHA256SUMS')
        sums[name] = digest

    def verified(name, limit):
        path = PACKAGE['PREFIX'] + name
        data = member(prebuilt, path, limit)
        if hashlib.sha256(data).hexdigest() != sums.get(path):
            raise ValueError(f'{name} differs from prebuilt SHA256SUMS')
        return data

    image = verified('Image.gz', BOOT_LIMIT)
    if not image.startswith(b'\x1f\x8b\x08'):
        raise ValueError('expected gzip Image.gz')
    dtb = verified(PANELS[panel], MIB)
    if dtb != (ROOT / 'dtbs' / PANELS[panel]).read_bytes():
        raise ValueError('prebuilt DTB differs from the selected native panel')
    return image + dtb


def properties(target, name):
    result = {}
    for line in STORAGE['lines'](member(target, name).decode('utf-8')):
        key, sep, value = line.partition('=')
        key = key.strip()
        # Android 16 dump-dynamic-partitions-info emits this line twice if
        # both ext and f2fs sparse output are disabled.
        if (name in (MISC, DYNAMIC) and key == 'build_non_sparse_super_partition'
                and result.get(key) == value == 'true'):
            continue
        if not sep or not key or key in result or '\0' in line:
            raise ValueError(f'ambiguous properties in {name}')
        result[key] = value.strip()
    return result


def number(value, key):
    if not re.fullmatch(r'(?:[0-9]{1,20}|0[xX][0-9a-fA-F]{1,16})', value):
        raise ValueError(f'missing or invalid {key}')
    return int(value, 16 if value.lower().startswith('0x') else 10)


def size(meta, key):
    value = number(meta.get(key, ''), key)
    if not 0 < value < 1 << 63 or value % 512:
        raise ValueError(f'invalid {key} size or sector alignment')
    return value


def partitions(meta):
    # Tulip uses existing physical partitions for LP. Android 16 reserves
    # dynamic_partition_retrofit for the regular A/B retrofit OTA path.
    incompatible = ('ab_update', 'virtual_ab', 'virtual_ab_retrofit', 'virtual_ab_compression',
                    'dynamic_partition_retrofit', 'build_retrofit_dynamic_partitions_ota_package')
    if (meta.get('use_dynamic_partitions') != 'true'
            or meta.get('super_metadata_device') != 'system'
            or any(meta.get(k, 'false') != 'false' for k in incompatible)):
        raise ValueError('expected A-only dynamic partitions with LP metadata on system')
    logical = STORAGE['LOGICAL']
    if sorted(meta.get('dynamic_partition_list', '').split()) != sorted(logical):
        raise ValueError('expected exactly the five Tulip logical partitions')
    devices = meta.get('super_block_devices', '').split()
    if sorted(devices) not in (['system'], ['system', 'vendor']):
        raise ValueError('missing or unsupported Tulip backing devices')
    capacities = [(d, size(meta, f'super_{d}_device_size')) for d in devices]
    total = size(meta, 'super_partition_size')
    if sum(n for _, n in capacities) != total:
        raise ValueError('super partition size differs from backing device sum')
    groups = meta.get('super_partition_groups', '').split()
    if (not groups or len(groups) != len(set(groups))
            or any(not re.fullmatch('[A-Za-z0-9_.-]+', g) for g in groups)):
        raise ValueError('missing or ambiguous super groups')
    budgets = {}
    for group in groups:
        names = meta.get(f'super_{group}_partition_list', '').split()
        if not names:
            raise ValueError('missing super group partition list')
        budgets[group] = size(meta, f'super_{group}_group_size'), tuple(names)
    if sorted(n for _, names in budgets.values() for n in names) != sorted(logical):
        raise ValueError('super groups disagree with the logical partition list')
    if sum(n for n, _ in budgets.values()) >= total:
        raise ValueError('super group sizes leave no room for LP metadata')
    expected = ({f'super_{d}_device_size' for d in devices}
                | {f'super_{g}_{suffix}' for g in groups for suffix in ('group_size', 'partition_list')})
    if any(re.fullmatch(r'super_.+_(?:device_size|group_size|partition_list)', key)
           and key not in expected for key in meta):
        raise ValueError('unexpected super device or group metadata')
    alignment = size(meta, 'super_partition_alignment') if 'super_partition_alignment' in meta else 512
    error_limit = size(meta, 'super_partition_error_limit') if 'super_partition_error_limit' in meta else total
    if error_limit > total:
        raise ValueError('super partition error limit exceeds backing capacity')
    return capacities, budgets, alignment, error_limit


def image_size(target, name):
    info = regular(target, f'IMAGES/{name}.img')
    with target.open(info) as stream:
        header = stream.read(28)
        if not header.startswith(b'\x3a\xff\x26\xed'):
            if info.file_size % 512:
                raise ValueError(f'unaligned raw {name} image')
            return info.file_size
        if len(header) != 28:
            raise ValueError(f'truncated sparse {name} image')
        _, major, _, file_hdr, chunk_hdr, block, blocks, chunks, _ = struct.unpack('<I4H4I', header)
        if (major != 1 or file_hdr != 28 or chunk_hdr != 12 or not block or block % 512
                or not blocks or not chunks or chunks * chunk_hdr > info.file_size - file_hdr):
            raise ValueError(f'invalid sparse {name} header')
        # Walk chunks without materializing the expanded filesystem. Verify
        # the header's block count before using it for the group size check.
        count = 0
        for _ in range(chunks):
            chunk = stream.read(chunk_hdr)
            if len(chunk) != chunk_hdr:
                raise ValueError(f'truncated sparse {name} chunk')
            kind, _, length, total = struct.unpack('<2H2I', chunk)
            payload = {0xcac1: block * length, 0xcac2: 4, 0xcac3: 0, 0xcac4: 4}.get(kind)
            if (payload is None or total != chunk_hdr + payload or (kind == 0xcac4) != (length == 0)
                    or length > blocks - count or payload > info.file_size - stream.tell()):
                raise ValueError(f'invalid sparse {name} chunk')
            count += length
            while payload:
                data = stream.read(min(payload, MIB))
                if not data:
                    raise ValueError(f'truncated sparse {name} payload')
                payload -= len(data)
        if count != blocks or stream.read(1):
            raise ValueError(f'inconsistent sparse {name} length')
        return block * blocks


def check_boot_inputs(target, meta):
    flags = ('no_boot', 'init_boot', 'vendor_boot', 'vendor_kernel_boot', 'recovery_as_boot', 'lz4_ramdisks')
    excluded = ('IMAGES/vendor_boot.img', 'IMAGES/init_boot.img', 'IMAGES/vendor_kernel_boot.img',
                'META/ab_partitions.txt', 'META/update_engine_config.txt', 'BOOT/second', 'BOOT/dtb')
    if (meta.get('boot_images', '').split() != ['boot.img']
            or any(meta.get(k, 'false') != 'false' for k in flags)
            or any(n in target.NameToInfo for n in excluded)
            or any(n.startswith(('INIT_BOOT/', 'VENDOR_BOOT/', 'VENDOR_KERNEL_BOOT/'))
                   for n in target.namelist())):
        raise ValueError('expected one A-only boot.img with a gzip ramdisk')
    if size(meta, 'boot_size') != BOOT_LIMIT:
        raise ValueError('boot_size differs from the Tulip boot partition')
    for key, expected in [('BOOT/base', 0), ('BOOT/pagesize', 4096)]:
        if number(member(target, key).decode('ascii').strip(), key) != expected:
            raise ValueError(f'{key} differs from Tulip boot geometry')
    # Releasetools appends these after BOOT/cmdline, base and pagesize.
    # Accept the board's explicit v0 offsets and AOSP's version arguments.
    offsets = {'--header_version': 0, '--kernel_offset': 0x8000,
               '--ramdisk_offset': 0x1000000, '--tags_offset': 0x100}
    seen = set()
    for field in ('mkbootimg_args', 'mkbootimg_version_args'):
        args = iter(shlex.split(meta.get(field, '')))
        for token in args:
            key, sep, value = token.partition('=')
            if not sep:
                value = next(args, '')
            if (key in seen or not value or value.startswith('-')
                    or (key in offsets and number(value, field) != offsets[key])
                    or (key not in offsets and key not in ('--os_version', '--os_patch_level'))):
                raise ValueError(f'unsupported or conflicting {field}')
            seen.add(key)


def check_layout(target):
    PREFLIGHT['check_layout'](target)
    if properties(target, 'VENDOR/build.prop').get('ro.product.vendor.device') != 'tulip':
        raise ValueError('expected a Tulip vendor build')
    meta = properties(target, MISC)
    dynamic = properties(target, DYNAMIC)
    # Each consumer reads its own dictionary. Never fill holes from the other.
    layout = partitions(meta)
    packaging = ('build_super_partition', 'build_super_empty_partition',
                 'build_non_sparse_super_partition', 'super_image_in_update_package',
                 'super_partition_warn_limit', 'lpmake')
    if layout != partitions(dynamic) or any(meta.get(key) != dynamic.get(key) for key in packaging):
        raise ValueError('conflicting dynamic partition metadata')
    check_boot_inputs(target, meta)
    _, budgets, alignment, error_limit = layout
    total = 0
    for group, (limit, names) in budgets.items():
        used = sum((image_size(target, name) + alignment - 1) // alignment * alignment for name in names)
        if used > limit:
            raise ValueError(f'expanded logical images exceed super group {group}')
        total += used
    if total > error_limit:
        raise ValueError('expanded logical images exceed super partition error limit')
    STORAGE['check_init'](member(target, 'VENDOR/etc/init/hw/init.tulip.rc').decode('ascii'))
    fstab = member(target, 'VENDOR/etc/fstab.tulip')
    STORAGE['check_fstab'](fstab.decode('ascii'), 'vendor')
    if member(target, 'BOOT/RAMDISK/fstab.tulip') != fstab:
        raise ValueError('staged ramdisk and vendor fstabs differ')
    return fstab


def check_ramdisk(ramdisk, fstab, init):
    # The shared newc reader stops at the first trailer. Bound expansion and
    # exclude concatenated archives that could replace the inspected files.
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
    raw = decoder.decompress(ramdisk, 128 * MIB + 1)
    if len(raw) > 128 * MIB or not decoder.eof or decoder.unused_data.strip(b'\0'):
        raise ValueError('expected a single bounded gzip ramdisk')
    found = False
    offset = 0
    for name, mode, data in BOOT['ramdisk_entries'](ramdisk):
        offset += ((111 + len(name) + 3) & ~3) + ((len(data) + 3) & ~3)
        name = name.removeprefix(b'./')
        if (b'\0' in name or (name != b'.' and any(part in (b'', b'.', b'..') for part in name.split(b'/')))):
            raise ValueError('ambiguous ramdisk path')
        if name == b'init' and data != init:
            raise ValueError('staged init differs from packed ramdisk init')
        leaf = name.rsplit(b'/', 1)[-1]
        if leaf.startswith(b'fstab.') or leaf == b'bootconfig':
            if found or name != b'fstab.tulip' or not stat.S_ISREG(mode) or data != fstab:
                raise ValueError('competing or mismatched packed ramdisk fstab or bootconfig')
            found = True
    if not found:
        raise ValueError('packed ramdisk lacks fstab.tulip')
    if raw[offset + 110:offset + 121] != b'TRAILER!!!\0' or raw[offset + 121:].strip(b'\0'):
        raise ValueError('unexpected data after ramdisk trailer')
    del raw
    BOOT['verify_test_init'](ramdisk)


def verify(target, prebuilt, panel):
    check_paths(target)
    check_paths(prebuilt)
    fstab = check_layout(target)
    kernel = expected_kernel(prebuilt, panel)
    data = member(target, 'IMAGES/boot.img', BOOT_LIMIT)
    try:
        header = BOOT['parse_header'](data)
    except SystemExit as exc:
        raise ValueError(str(exc)) from None
    if (header['page'], header['kernel_addr'], header['ramdisk_addr'], header['tags'],
            header['second_size']) != (4096, 0x8000, 0x1000000, 0x100, 0):
        raise ValueError('unexpected Tulip boot geometry')
    if data[4096:4096 + header['kernel_size']] != kernel:
        raise ValueError('packed kernel differs from Image.gz plus selected DTB')
    if member(target, 'BOOT/kernel', BOOT_LIMIT) != kernel:
        raise ValueError('BOOT/kernel differs from the packed kernel')
    command = (data[64:576] + data[608:1632]).rstrip(b'\0').decode('ascii')
    if not re.fullmatch(r'[ -~]+', command):
        raise ValueError('ambiguous boot command line')
    STORAGE['check_boot'](command)
    if command != member(target, 'BOOT/cmdline').decode('ascii').removesuffix('\n'):
        raise ValueError('BOOT/cmdline differs from the packed command line')
    start = header['ramdisk_offset']
    init = member(target, 'BOOT/RAMDISK/init', BOOT_LIMIT)
    check_ramdisk(data[start:start + header['ramdisk_size']], fstab, init)
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target_files', type=Path)
    parser.add_argument('prebuilt_zip', type=Path)
    parser.add_argument('--panel', required=True, choices=PANELS)
    args = parser.parse_args()
    try:
        with ZipFile(args.target_files) as target, ZipFile(args.prebuilt_zip) as prebuilt:
            digest = verify(target, prebuilt, args.panel)
    except (OSError, EOFError, ValueError, BadZipFile, NotImplementedError, zlib.error,
            struct.error, PREFLIGHT['Blocked'], STORAGE['Blocked']) as error:
        parser.exit(1, f'BLOCKED — {error}\n')
    print(f'PASS — Tulip {args.panel} retrofit boot matches the prebuilt and target-files layout. '
          f'boot.img SHA-256 {digest}')


if __name__ == '__main__':
    main()
