"""Compare Tulip target-files with its ext4 vendor image and validate the QSEECom context."""
import argparse
import ctypes as c
import os
from pathlib import Path
import re
import runpy
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
MIB = 1 << 20
POLICY = 'VENDOR/etc/selinux/precompiled_sepolicy'
CONTEXTS = ('SYSTEM/etc/selinux/plat_file_contexts', 'SYSTEM_EXT/etc/selinux/system_ext_file_contexts',
            'PRODUCT/etc/selinux/product_file_contexts', 'VENDOR/etc/selinux/vendor_file_contexts',
            'ODM/etc/selinux/odm_file_contexts')


class Blocked(Exception):
    pass


def vendor_image(package, work):
    entry = package.getinfo('IMAGES/vendor.img')
    if not 0 < entry.file_size <= 4096 * MIB:
        raise Blocked('unsupported vendor image size')
    image = work / 'vendor.img'
    with package.open(entry) as source, image.open('xb') as dest:
        header = source.read(28)
        dest.write(header)
        shutil.copyfileobj(source, dest, MIB)
    if header[:4] == b'\x3a\xff\x26\xed':
        size, blocks = struct.unpack_from('<II', header, 12)
        if not 0 < size * blocks <= 4096 * MIB:
            raise Blocked('unsupported expanded image size')
        raw = work / 'vendor.raw'
        subprocess.run(['simg2img', image, raw], capture_output=True, check=True)
        if raw.stat().st_size != size * blocks:
            raise Blocked('incomplete sparse image')
        image = raw
    return image


def compare(package, image, member, optional=False):
    path = member.removeprefix('VENDOR')

    def debugfs(command):
        result = subprocess.run(['debugfs', '-R', f'{command} {path}', image], check=True,
                                capture_output=True, env={**os.environ, 'LC_ALL': 'C'})
        # debugfs also returns zero for missing files and filesystem errors.
        errors = [line.strip() for line in result.stderr.splitlines() if not line.startswith(b'debugfs ')]
        if errors:
            if (command == 'stat' and not result.stdout and
                    errors == [path.encode() + b': File not found by ext2_lookup']):
                return None
            raise Blocked(f'cannot inspect image member {path}')
        return result.stdout

    info = debugfs('stat')
    if optional and member not in package.namelist():
        if info is not None:
            raise Blocked(f'unlisted image member {path}')
        return None
    if info is None:
        raise Blocked(f'missing image member {path}')
    entry = package.getinfo(member)
    if not 0 < entry.file_size <= 16 * MIB or stat.S_ISLNK(entry.external_attr >> 16):
        raise Blocked('invalid packaged vendor input')
    size = re.search(rb'\bSize:\s+(\d+)', info)
    if b'Type: regular' not in info or not size or int(size[1]) != entry.file_size:
        raise Blocked(f'missing or mismatched image member {path}')
    data = package.read(entry)
    if data != debugfs('cat'):
        raise Blocked(f'image content mismatch for {path}')
    return data


def lookup(library, contexts):
    class Option(c.Structure):
        _fields_ = [('type', c.c_int), ('value', c.c_char_p)]

    lib = c.CDLL(library)
    lib.selabel_open.argtypes = [c.c_uint, c.POINTER(Option), c.c_uint]
    lib.selabel_open.restype = c.c_void_p
    lib.selabel_close.argtypes = [c.c_void_p]
    lib.selabel_close.restype = None
    lib.selabel_lookup_raw.argtypes = [c.c_void_p, c.POINTER(c.c_char_p), c.c_char_p, c.c_int]
    lib.freecon.argtypes = [c.c_char_p]
    lib.freecon.restype = None
    # SELABEL_CTX_FILE, SELABEL_OPT_PATH and SELABEL_OPT_BASEONLY
    options = (Option * 2)(Option(3, bytes(contexts)), Option(2, b'1'))
    handle = lib.selabel_open(0, options, len(options))
    if not handle:
        return False
    context = c.c_char_p()
    try:
        if lib.selabel_lookup_raw(handle, c.byref(context), b'/dev/qseecom', stat.S_IFCHR | 0o660):
            return False
        return context.value == b'u:object_r:tee_device:s0'
    finally:
        if context.value is not None:
            lib.freecon(context)
        lib.selabel_close(handle)


def verify(package, args, work):
    check = runpy.run_path(str(HERE.parents[5] / 'scripts/check-tulip-qseecom.py'))['check']
    check(package, args.header.read_text())
    image = vendor_image(package, work)
    for member in ('VENDOR/build.prop', 'VENDOR/etc/build.prop', 'VENDOR/ueventd.rc'):
        compare(package, image, member, optional=True)
    compare(package, image, 'VENDOR/etc/ueventd.rc')
    compare(package, image, CONTEXTS[3])
    print('Vendor image matches the packaged ueventd rule and vendor file contexts.', flush=True)
    contexts = work / 'file_contexts'
    with contexts.open('xb') as output:
        for member in CONTEXTS:
            if member not in package.namelist() and member not in (CONTEXTS[0], CONTEXTS[3]):
                continue
            entry = package.getinfo(member)
            if entry.file_size > 4 * MIB or stat.S_ISLNK(entry.external_attr >> 16):
                raise Blocked('invalid split file contexts')
            output.write(package.read(entry) + b'\n')
    # Keep libselinux diagnostics and any input text out of the report.
    child = subprocess.run([sys.executable, '-IB', __file__, '--lookup', args.libselinux, contexts],
                           capture_output=True)
    if child.returncode:
        raise Blocked('host libselinux could not establish the expected character-device label')
    print('Host lookup for /dev/qseecom as a character device resolves to tee_device.', flush=True)
    if POLICY not in package.namelist():
        raise Blocked('vendor precompiled policy absent, check the policy selected by Android init')
    policy = work / 'precompiled_sepolicy'
    policy.write_bytes(compare(package, image, POLICY))
    if not shutil.which(args.checkfc):
        raise Blocked('Android checkfc required for binary policy validation')
    if subprocess.run([args.checkfc, policy, contexts], capture_output=True).returncode:
        raise Blocked('Android checkfc rejected the packaged contexts or policy')
    print('Android checkfc accepted the contexts against the packaged vendor policy.')
    print('Installed build identity, policy selection, enforcement and HAL access remain unverified.')


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--lookup':
        sys.exit(0 if lookup(sys.argv[2], Path(sys.argv[3])) else 1)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target_files', type=Path)
    parser.add_argument('header', type=Path)
    parser.add_argument('--checkfc', default='checkfc')
    parser.add_argument('--libselinux', default='libselinux.so.1')
    args = parser.parse_args()
    try:
        with ZipFile(args.target_files) as package, tempfile.TemporaryDirectory(dir=HERE) as work:
            verify(package, args, Path(work))
    except Blocked as exc:
        parser.exit(1, f'BLOCKED — {exc}\n')
    except Exception:
        parser.exit(1, 'BLOCKED — check Tulip package inputs, AID header, image format and host tools\n')
