"""Compare SELinux best-match labels for both Tulip eMMC controller paths."""
import argparse
import ctypes as c
import hashlib
from pathlib import Path
import re
import runpy
import stat
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DT = runpy.run_path(str(ROOT / 'scripts/tulip-vendor-dtb.py'))
POLICY_HASH = 'ada0f53b15afdf3ea494c4a3c92048b53012ecf9726d4c118d2c909a685b7379'
GENERIC = 'u:object_r:block_device:s0'


class Option(c.Structure):
    _fields_ = [('type', c.c_int), ('value', c.c_char_p)]


def lookup(lib, handle, dtb, expected, native):
    tree = DT['tree'](dtb.read_bytes())
    _, bus, node = tree['/aliases']['mmc0'].decode().rstrip('\0').split('/')
    name, address = node.split('@')
    ctrl = f'/dev/block/platform/{bus}/{address}.{name}'
    for part, label in expected.items():
        # The partition number is immaterial to by-name labeling. Use a
        # synthetic number where the handset log didn't establish a mapping.
        number = {'userdata': 64, 'cache': 60, 'persist': 53, 'ssd': 5, 'logdump': 55}.get(part, 999)
        dev = f'mmcblk0p{number}'
        links = (c.c_char_p * 4)(f'{ctrl}/by-name/{part}'.encode(),
                                f'/dev/block/by-name/{part}'.encode(),
                                f'{ctrl}/{dev}'.encode(), None)
        context = c.c_char_p()
        if lib.selabel_lookup_best_match_raw(handle, c.byref(context), f'/dev/block/{dev}'.encode(),
                                              links, stat.S_IFBLK | 0o600):
            raise ValueError(f'lookup failed for {part}')
        actual = context.value.decode()
        lib.freecon(context)
        want = label if dtb == native else GENERIC
        if actual != want:
            raise ValueError(f'{ctrl} {part} returned {actual}, expected {want}')
    print(f'PASS {ctrl} ({len(expected)} names)')


def check(policy):
    data = policy.read_bytes()
    if hashlib.sha256(data).hexdigest() != POLICY_HASH:
        raise ValueError('expected the pinned Project Infinity-X QPR3 SDM660 file_contexts')
    lines = [s for s in data.decode().splitlines()
             if s.startswith('/dev/block/platform/soc/c0c4000.sdhci/by-name/')]
    expected = {}
    for line in lines:
        pattern, label = line.split()[:2]
        # Exercise literal names and both slot suffixes in the reference file.
        for slot in ('a', 'b'):
            part = pattern.rsplit('/', 1)[1].replace('[ab]', slot)
            if not re.fullmatch(r'[a-zA-Z0-9_-]+', part):
                raise ValueError(f'unexpected pattern {pattern}')
            expected[part] = label
    if not {'userdata', 'cache', 'persist', 'ssd', 'logdump'} <= expected.keys():
        raise ValueError('required eMMC rules are missing')
    check_paths(lines, expected, DT['vendor_path'])

    # AOSP product uses the original DT, separately from the qcom diagnostic.
    device = ROOT / 'android/device/generic/sdm660'
    rules = [line for board in ('shared', 'tulip')
             for line in (device / board / 'sepolicy/file_contexts').read_text().splitlines()
             if line.startswith('/dev/block/platform/soc@0/')]
    check_paths(rules, {
        'userdata': 'u:object_r:userdata_block_device:s0',
        'cache': 'u:object_r:cache_block_device:s0',
        'logdump': 'u:object_r:metadata_block_device:s0',
    }, DT['stock_path'])


def check_paths(lines, expected, native):
    # Use an isolated file backend. This neither reads nor loads system policy.
    lib = c.CDLL('libselinux.so.1')
    lib.selabel_open.argtypes = [c.c_uint, c.POINTER(Option), c.c_uint]
    lib.selabel_open.restype = c.c_void_p
    lib.selabel_lookup_best_match_raw.argtypes = [
        c.c_void_p, c.POINTER(c.c_char_p), c.c_char_p, c.POINTER(c.c_char_p), c.c_int]
    lib.selabel_close.argtypes = [c.c_void_p]
    lib.freecon.argtypes = [c.c_char_p]
    with tempfile.TemporaryDirectory(dir=ROOT / 'out') as work:
        fixture = Path(work) / 'file_contexts'
        fixture.write_text(f'/dev/block/.* {GENERIC}\n' + '\n'.join(lines) + '\n')
        # SELABEL_CTX_FILE, SELABEL_OPT_PATH and SELABEL_OPT_BASEONLY.
        handle = lib.selabel_open(0, (Option * 2)(Option(3, bytes(fixture)), Option(2, b'1')), 2)
        if not handle:
            raise ValueError('could not initialize libselinux file lookup')
        try:
            for dtb in (DT['stock_path'], DT['vendor_path']):
                lookup(lib, handle, dtb, expected, native)
        finally:
            lib.selabel_close(handle)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file_contexts', type=Path)
    check(parser.parse_args().file_contexts)
