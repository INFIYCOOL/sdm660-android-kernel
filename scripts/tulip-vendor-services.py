#!/usr/bin/env python3
"""Identify Tulip security HALs and allocator dependencies in an extracted vendor tree."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess


SERVICE = re.compile(r'^\s*service\s+(\S+)\s+/(?:system/)?vendor/(bin/[\w./@+-]+)(?:\s|$)')
SECURITY = re.compile(r'keymaster|keymint|gatekeeper|qseecom|qteeconnector', re.I)
DEVICES = ('/dev/qseecom', '/dev/ion', '/dev/dma_heap/system', '/dev/tee0', '/dev/smcinvoke')
FIRMWARE = ('/vendor/firmware_mnt/image', '/vendor/firmware', 'keymaster', 'keymaster64', 'gatekeeper')
IMPORTS = re.compile(r'\bUND\s+((?:QSEECom_|ion_|DmabufHeap|AHardwareBuffer_)\w+)')


def local_file(root, relative):
    path = root / relative
    if not path.resolve().is_relative_to(root):
        raise ValueError(f'path outside vendor tree: {relative}')
    return path if path.is_file() else None


def elf_info(path):
    # Inspect metadata only. Never load or run vendor executables on the host.
    data = path.read_bytes()
    if len(data) < 52 or data[:4] != b'\x7fELF' or data[4] not in (1, 2):
        raise ValueError(f'invalid ELF file: {path.name}')
    output = subprocess.check_output(['readelf', '-Wd', '--dyn-syms', path], text=True,
                                     env={**os.environ, 'LC_ALL': 'C'})
    return {'bits': data[4] * 32, 'sha256': hashlib.sha256(data).hexdigest(),
            'needed': sorted(set(re.findall(r'\(NEEDED\).*?\[([^\]]+)\]', output))),
            'interface_imports': sorted(set(IMPORTS.findall(output))),
            'firmware_strings': [name for name in FIRMWARE if b'\0' + name.encode() + b'\0' in data],
            'device_strings': [name for name in DEVICES if name.encode() + b'\0' in data]}


def inventory(root):
    root = root.resolve(strict=True)
    services = []
    files = {}
    for rc in sorted(root.glob('etc/init/**/*.rc')):
        path = local_file(root, rc.relative_to(root))
        if not path:
            continue
        for line in path.read_text(errors='replace').splitlines():
            match = SERVICE.match(line)
            if match and SECURITY.search(match[0]):
                services.append({'service': match[1], 'binary': match[2],
                                 'init': str(rc.relative_to(root))})
    pending = {s['binary'] for s in services}
    # Service binaries load passthrough HALs at runtime. Those implementations
    # and the listener daemon may have no incoming DT_NEEDED references.
    for directory in ('bin', 'bin/hw', 'lib', 'lib64', 'lib/hw', 'lib64/hw'):
        for path in (root / directory).glob('*'):
            if (SECURITY.search(path.name) and (directory.startswith('bin') or path.suffix == '.so')
                    and local_file(root, path.relative_to(root))):
                pending.add(str(path.relative_to(root)))
    missing = set()
    while pending:
        relative = pending.pop()
        if relative in files or relative in missing:
            continue
        path = local_file(root, relative)
        if not path:
            missing.add(relative)
            continue
        info = files[relative] = elf_info(path)
        lib = 'lib64' if info['bits'] == 64 else 'lib'
        for name in info['needed']:
            if not re.fullmatch(r'[\w.@+-]+\.so', name):
                continue
            dep = f'{lib}/{name}'
            if local_file(root, dep) or SECURITY.search(name):
                pending.add(dep)
    # qseecom-service alone cannot account for the two early HALs in the Tulip log.
    names = ' '.join(f"{s['service']} {s['binary']}" for s in services).lower()
    missing_services = [label for label, pattern in (('keymaster/keymint', r'keymaster|keymint'),
                                                     ('gatekeeper', r'gatekeeper'))
                        if not re.search(pattern, names)]
    return {'services': services, 'files': files, 'missing_vendor_paths': sorted(missing),
            'missing_service_families': missing_services}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('vendor', type=Path, help='extracted vendor directory containing etc/init')
    args = parser.parse_args()
    try:
        report = inventory(args.vendor)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'{exc}\n')
    print(json.dumps(report, sort_keys=True, indent=2))
    if report['missing_service_families'] or report['missing_vendor_paths']:
        parser.exit(1, 'Incomplete vendor service inventory. Check the extracted paths.\n')
