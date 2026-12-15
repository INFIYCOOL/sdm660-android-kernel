"""Compare the API 36 r02 SDK's committed policy with offline libsepol decisions."""
import argparse
from collections import Counter
import ctypes as c
import hashlib
from pathlib import Path
import re
import sys


DIGEST = '67f1cb9711f844f964ce93eba2139b1966d5d9e8ccc9b48bd8b60b8e1970234c'
PAIRS = [('init', target) for target in ('gsid_prop', 'init_perf_lsm_hooks_prop',
         'init_service_status_private_prop', 'init_svc_debug_prop', 'vendor_default_prop')]
PAIRS.append(('ueventd', 'cold_boot_done_prop'))


class Decision(c.Structure):
    _fields_ = [(name, c.c_uint32) for name in ('allowed', 'decided', 'auditallow', 'auditdeny', 'seqno')]


def checked(func, *args):
    if func(*args) != 0:
        raise ValueError(f'{func.__name__} failed')


def check(policy, console, library):
    log = console.read_text(errors='replace')
    data = policy.read_bytes()
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError('Unexpected SDK vendor policy')
    loads = re.findall(r'SDK_AV committed bytes=(\d+) sha256=([a-f0-9]+)', log)
    if loads != [(str(len(data)), DIGEST)]:
        raise ValueError('Missing, repeated or different guest policy load')
    for name, expected in [('index', '99'), ('set_index', '1')]:
        if set(re.findall(rf'SDK_AV property_service {name}=(\d+)', log)) != {expected}:
            raise ValueError(f'Guest property_service {name} missing or inconsistent')
    events = Counter(re.findall(r'type=1107\b.*?avc:\s+denied\s+\{ set \}.*?'
                                r'scontext=u:r:(\w+):s0 tcontext=u:object_r:(\w+):s0 '
                                r'tclass=property_service permissive=0', log))
    lib = c.CDLL(library)
    libc = c.CDLL(None)
    libc.fopen.restype = c.c_void_p
    libc.fopen.argtypes = [c.c_char_p, c.c_char_p]
    libc.fclose.argtypes = [c.c_void_p]
    u32 = c.c_uint32
    u16 = c.c_uint16
    lib.sepol_set_policydb_from_file.argtypes = [c.c_void_p]
    lib.sepol_string_to_security_class.argtypes = [c.c_char_p, c.POINTER(u16)]
    lib.sepol_string_to_av_perm.argtypes = [u16, c.c_char_p, c.POINTER(u32)]
    lib.sepol_context_to_sid.argtypes = [c.c_char_p, c.c_size_t, c.POINTER(u32)]
    lib.sepol_compute_av.argtypes = [u32, u32, u16, u32, c.POINTER(Decision)]
    fp = libc.fopen(bytes(policy), b'rb')
    if not fp:
        raise OSError('Cannot open precompiled policy')
    try:
        checked(lib.sepol_set_policydb_from_file, fp)
    finally:
        libc.fclose(fp)
    cls, mask = u16(), u32()
    checked(lib.sepol_string_to_security_class, b'property_service', c.byref(cls))
    checked(lib.sepol_string_to_av_perm, cls, b'set', c.byref(mask))
    if (cls.value, mask.value) != (99, 1):
        raise ValueError('Unexpected property service class or permission')

    def sid(context):
        result = u32()
        checked(lib.sepol_context_to_sid, context.encode(), len(context) + 1, c.byref(result))
        return result

    print(f'Guest and vendor SHA-256 {DIGEST}, class={cls.value}, set={mask.value:#x}')
    for source, target in PAIRS + [('shell', 'cold_boot_done_prop')]:
        av = Decision()
        checked(lib.sepol_compute_av, sid(f'u:r:{source}:s0'), sid(f'u:object_r:{target}:s0'),
                cls, mask, c.byref(av))
        print(f'{source} -> {target} offline_allowed={av.allowed:#x} guest_denials={events[source, target]}')
        if bool(av.allowed & mask.value) != (source != 'shell'):
            raise ValueError('Unexpected offline policy decision')
    print(f'Offline comparison complete. Observed {sum(events.values())} guest denials in {len(events)} pairs.')
    print('Use android_second_stage.py for the boot verdict.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('precompiled_policy', type=Path)
    parser.add_argument('console', type=Path)
    parser.add_argument('--libsepol', default='libsepol.so.2')
    args = parser.parse_args()
    try:
        check(args.precompiled_policy, args.console, args.libsepol)
    except (OSError, AttributeError, ValueError) as error:
        sys.exit(str(error))
