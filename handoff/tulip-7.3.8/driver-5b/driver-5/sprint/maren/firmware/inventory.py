"""Read only the split-image layout metadata for Tulip Keymaster and common libraries."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import stat
import struct
import sys


APPS = ('keymaster', 'keymaster64')
LIBRARIES = {32: 'cmnlib', 64: 'cmnlib64'}
NAMES = (*APPS, *LIBRARIES.values())
UINT32_MAX = (1 << 32) - 1
COLD_BUDGET = 4 * 1024 * 1024
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
LIMITS = ['product_match_unverified', 'signatures_unverified', 'payloads_unread',
          'loader_selection_unknown', 'secure_load_unverified']


class Invalid(Exception):
    pass


@contextmanager
def directory(path):
    # Walk components without following a link, then use only directory-relative names.
    path = Path(path)
    fd = os.open(path.anchor or '.', DIRECTORY)
    try:
        for part in path.parts[1:] if path.anchor else path.parts:
            child = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def snapshot(root):
    entries = {name: {} for name in NAMES}
    ambiguous = set()
    with os.scandir(root) as listing:
        for entry in listing:
            stem, _, suffix = entry.name.partition('.')
            name = stem.lower()
            if name not in entries or not re.match(r'(?i)^(?:mdt$|b[0-9])', suffix):
                continue
            if stem != name or not re.fullmatch(r'mdt|b[0-9]{2}', suffix):
                ambiguous.add(name)
                continue
            entries[name][suffix] = entry.stat(follow_symlinks=False)
    return entries, ambiguous


def field(fd, offset, fmt):
    length = struct.calcsize(fmt)
    data = os.pread(fd, length, offset)
    if len(data) != length:
        raise Invalid('truncated_mdt')
    return struct.unpack(fmt, data)


def layout(fd, size):
    # Read only ELF identification, table location/dimensions and p_filesz.
    # No segment type is filtered, including header and hash records.
    if size > UINT32_MAX:
        raise Invalid('length_overflow')
    magic, cls, endian, version = field(fd, 0, '<4sBBB')
    if magic != b'\x7fELF' or cls not in (1, 2) or endian != 1 or version != 1:
        raise Invalid('invalid_elf')
    if cls == 1:
        header, stride, width, file_size_offset = 52, 32, '<I', 16
        start, = field(fd, 28, width)
        actual, count = field(fd, 42, '<HH')
    else:
        header, stride, width, file_size_offset = 64, 56, '<Q', 32
        start, = field(fd, 32, width)
        actual, count = field(fd, 54, '<HH')
    if size < header or actual != stride or not 1 <= count <= 100 or not header <= start <= size - count * stride:
        raise Invalid('invalid_table')
    lengths = [field(fd, start + i * stride + file_size_offset, width)[0] for i in range(count)]
    total = size + sum(lengths)
    if total > UINT32_MAX:
        raise Invalid('length_overflow')
    if total == size:
        raise Invalid('empty_segments')
    return cls * 32, lengths, total


def inspect(root, name, files, ambiguous):
    if ambiguous:
        raise Invalid('ambiguous_names')
    if not files:
        return {'status': 'absent'}
    if 'mdt' not in files:
        raise Invalid('orphan_segments')
    if any(not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 for info in files.values()):
        raise Invalid('linked_or_nonregular')
    info = files['mdt']
    fd = os.open(name + '.mdt', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                 dir_fd=root)
    try:
        if identity(os.fstat(fd)) != identity(info):
            raise Invalid('input_changed')
        bits, lengths, total = layout(fd, info.st_size)
    finally:
        os.close(fd)
    row = {'status': 'complete', 'elf_bits': bits, 'mdt_bytes': info.st_size,
           'segments': len(lengths), 'image_bytes': total, 'within_4mib': total <= COLD_BUDGET}
    if name in APPS:
        row['requires'] = LIBRARIES[bits]
    elif name != LIBRARIES[bits]:
        row['status'] = 'wrong_library_class'
    expected = {i: length for i, length in enumerate(lengths)}
    actual = {int(key[1:]): value.st_size for key, value in files.items() if key != 'mdt'}
    for label, indices in [('missing', expected.keys() - actual.keys()),
                           ('extra', actual.keys() - expected.keys()),
                           ('wrong_length', {i for i in actual.keys() & expected.keys()
                                             if actual[i] != expected[i]})]:
        if indices:
            row[label] = sorted(indices)
            if row['status'] == 'complete':
                row['status'] = 'segment_mismatch'
    return row


def inventory(path):
    with directory(path) as root:
        before = identity(os.fstat(root))
        entries, ambiguous = snapshot(root)
        rows = {}
        for name in NAMES:
            try:
                rows[name] = inspect(root, name, entries[name], name in ambiguous)
            except Invalid as error:
                rows[name] = {'status': str(error)}
            except OSError:
                rows[name] = {'status': 'unreadable'}
        # Check the directory and every selected inode again, including files
        # whose size stayed the same. Suppress results from changing inputs.
        for name, files in entries.items():
            for suffix, previous in files.items():
                current = os.stat(name + '.' + suffix, dir_fd=root, follow_symlinks=False)
                if identity(previous) != identity(current):
                    raise Invalid('input_changed')
        if before != identity(os.fstat(root)):
            raise Invalid('input_changed')

    complete = any(rows[name]['status'] == 'complete' for name in APPS)
    for name in APPS:
        row = rows[name]
        if 'requires' in row:
            row['dependency'] = rows[row['requires']]['status']
            if row['dependency'] != 'complete':
                complete = False
    complete = complete and all(row['status'] in ('complete', 'absent') for row in rows.values())
    return {'layout_complete': complete, 'sets': rows, 'limitations': LIMITS}


def main(args):
    if len(args) != 1 or not args[0]:
        print('Usage: python3 -I -B inventory.py IMAGE_DIRECTORY', file=sys.stderr)
        return 2
    try:
        report = inventory(args[0])
    except (Invalid, OSError, ValueError) as error:
        report = {'layout_complete': False, 'sets': {}, 'limitations': LIMITS,
                  'error': str(error) if isinstance(error, Invalid) else 'input_unavailable'}
    print(json.dumps(report, sort_keys=True))
    return 0 if report['layout_complete'] else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
