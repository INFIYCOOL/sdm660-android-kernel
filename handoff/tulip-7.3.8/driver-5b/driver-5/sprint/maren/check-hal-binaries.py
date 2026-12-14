"""Check the two declared QTI services against an independent Tulip build record."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import runpy
import stat
import struct
import sys
from zipfile import ZipFile


services = runpy.run_path(str(Path(__file__).with_name('check-services.py')))
Blocked = services['Blocked']
MEMBERS = {name: 'VENDOR/' + path.removeprefix('/vendor/')
           for name, path in services['SERVICES'].items()}
ABIS = {
    'arm': (1, 40, b'/system/bin/linker\0', struct.Struct('<16sHHIIIIIHHHHHH'),
            struct.Struct('<8I')),
    'arm64': (2, 183, b'/system/bin/linker64\0', struct.Struct('<16sHHIQQQIHHHHHH'),
              struct.Struct('<II6Q')),
}


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise Blocked('duplicate build record field')
    return result


def expectations(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise Blocked('expected regular build record')
    with path.open('rb') as source:
        data = source.read(16385)
    if len(data) > 16384:
        raise Blocked('oversized build record')
    try:
        record = json.loads(data.decode('ascii'), object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise Blocked('malformed build record') from None
    if not isinstance(record, dict) or set(record) != {'vendor_fingerprint', *MEMBERS}:
        raise Blocked('expected vendor fingerprint and both service records')
    fingerprint = record['vendor_fingerprint']
    if not isinstance(fingerprint, str) or not re.fullmatch(
            r'[\w.-]+/[\w.-]+/tulip:[\w.-]+/[\w.-]+/[\w.-]+:(user|userdebug|eng)/[\w.,-]+',
            fingerprint, re.ASCII):
        raise Blocked('invalid Tulip reference fingerprint')
    for name in MEMBERS:
        item = record[name]
        if (not isinstance(item, dict) or set(item) != {'abi', 'sha256'} or
                not isinstance(item['abi'], str) or item['abi'] not in ABIS or
                not isinstance(item['sha256'], str) or
                not re.fullmatch('[0-9a-f]{64}', item['sha256'])):
            raise Blocked(f'{name} requires an explicit ABI and SHA-256')
    return record


def check_elf(name, data, abi):
    elf_class, machine, linker, header, program = ABIS[abi]
    if len(data) < header.size or data[:7] != b'\x7fELF' + bytes([elf_class, 1, 1]):
        raise Blocked(f'{name} invalid ELF identification or class')
    (_, kind, arch, version, entry, offset, _, _, size, stride, count,
     _, _, _) = header.unpack_from(data)
    if arch != machine or kind != 3 or version != 1:
        raise Blocked(f'{name} expected Android PIE and matching machine')
    if (size != header.size or stride != program.size or not 1 <= count <= 1024
            or offset < size or offset + stride * count > len(data)):
        raise Blocked(f'{name} invalid program header table')

    interpreters = []
    executable_entry = False
    for pos in range(offset, offset + count * stride, stride):
        fields = program.unpack_from(data, pos)
        if elf_class == 1:
            segment, start, address, _, length, memory, flags, align = fields
        else:
            segment, flags, start, address, _, length, memory, align = fields
        if start + length > len(data):
            raise Blocked(f'{name} segment outside file')
        if segment == 3:  # PT_INTERP
            if length != len(linker):
                raise Blocked(f'{name} invalid interpreter size')
            interpreters.append(data[start:start + length])
        elif segment == 1:  # PT_LOAD
            if (length > memory or (align > 1 and
                    (align & (align - 1) or start % align != address % align))):
                raise Blocked(f'{name} invalid load segment')
            if flags & 1 and entry and address <= entry < address + length:
                executable_entry = True
    if interpreters != [linker]:
        raise Blocked(f'{name} missing, duplicate or mismatched interpreter')
    if not executable_entry:
        raise Blocked(f'{name} entry outside executable file-backed segment')


def check_build(package, expected):
    fingerprints = []
    for path in services['PROPS'].intersection(package.namelist()):
        for line in package.read(path).decode('utf-8').splitlines():
            key, _, value = line.partition('=')
            if key.strip() == 'ro.vendor.build.fingerprint':
                fingerprints.append(value.strip())
    if fingerprints != [expected]:
        raise Blocked('missing, duplicate or mismatched vendor fingerprint')


def check(package, record):
    # Reuse the exact init declarations, path definitions and ZIP ambiguity checks.
    services['check'](package)
    check_build(package, record['vendor_fingerprint'])
    for name, path in MEMBERS.items():
        try:
            info = package.getinfo(path)
        except KeyError:
            raise Blocked(f'{name} missing executable') from None
        for parent in PurePosixPath(path).parents[:-1]:
            if str(parent) in package.NameToInfo:
                raise Blocked(f'{name} ambiguous executable parent')
            directory = package.NameToInfo.get(str(parent) + '/')
            if directory and not stat.S_ISDIR(directory.external_attr >> 16):
                raise Blocked(f'{name} unsupported executable parent')
        if any(entry.filename.startswith(path + '/') for entry in package.infolist()):
            raise Blocked(f'{name} conflicting executable directory')
        mode = info.external_attr >> 16
        if info.create_system != 3 or not stat.S_ISREG(mode) or not mode & 0o111:
            raise Blocked(f'{name} expected regular executable ZIP member')
        if not 0 < info.file_size <= 16 * 1024 * 1024:
            raise Blocked(f'{name} empty or oversized executable')
        data = package.read(info)
        if len(data) != info.file_size or hashlib.sha256(data).hexdigest() != record[name]['sha256']:
            raise Blocked(f'{name} SHA-256 mismatch')
        check_elf(name, data, record[name]['abi'])


def main(args):
    if len(args) != 2:
        print('Usage: python3 -I -B check-hal-binaries.py TARGET_FILES.zip REVIEW.json', file=sys.stderr)
        return 2
    try:
        record = expectations(Path(args[1]))
        with ZipFile(args[0]) as package:
            check(package, record)
    except Blocked as error:
        print(f'BLOCKED — {error}', file=sys.stderr)
        return 1
    except Exception:
        # Archive and decoder errors can include filenames or input bytes.
        print('BLOCKED — unreadable target-files ZIP or build record', file=sys.stderr)
        return 1
    for name in MEMBERS:
        abi = record[name]['abi']
        print(f'{name} matched {abi} ELF, Android interpreter and reference SHA-256')
    print('Packaged files only. Installed identity and runtime loading remain unknown.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
