"""Check declared Tulip QTI HAL identities in target-files without extracting files."""
from pathlib import PurePosixPath
import re
import stat
import sys
from zipfile import ZipFile


SERVICES = {
    'keymaster-3-0': '/vendor/bin/hw/android.hardware.keymaster@3.0-service-qti',
    'gatekeeper-1-0': '/vendor/bin/hw/android.hardware.gatekeeper@1.0-service-qti',
}
PROPS = {'VENDOR/build.prop', 'VENDOR/etc/build.prop'}
INIT = re.compile(r'(?:(?:SYSTEM|SYSTEM_EXT|PRODUCT|VENDOR|ODM|SYSTEM/vendor|VENDOR/odm|SYSTEM/system_ext|SYSTEM/product)/'
                  r'|ROOT/|BOOT/RAMDISK/|VENDOR_BOOT/RAMDISK/|INIT_BOOT/RAMDISK/).+\.rc$')
HAL = re.compile(r'keymaster|gatekeeper', re.I)


class Blocked(Exception):
    """Only fixed messages or known service names may reach the caller."""


def sections(text):
    # Android init uses section keywords, not indentation. Do not attach an
    # action's options or a later service's identity to the preceding service.
    section = []
    if '\x00' in text or re.search(r'\r(?!\n)', text):
        raise Blocked('Unsupported control character in init input')
    text = text.replace('\r\n', '\n')
    if re.search(r'(?:#.*|\\)\\\n', text):
        raise Blocked('Ambiguous init continuation')
    for line in re.sub(r'\\\n[ \t]*', '', text).split('\n'):
        line = re.split(r'(?:^|[ \t])#', line, maxsplit=1)[0].strip(' \t\r')
        if not line:
            continue
        if line.endswith('\\'):
            raise Blocked('Incomplete init continuation')
        fields = re.split(r'[ \t]+', line)
        if fields[0] in ('service', 'on', 'import'):
            if section:
                yield section
            section = []
            if fields[0] == 'service':
                if len(fields) < 3 or any(c in ''.join(fields[1:3]) for c in '"\\$'):
                    raise Blocked('Unsupported service declaration')
                section = [fields]
        elif '"' in fields[0] or '\\' in fields[0]:
            raise Blocked('Unsupported init keyword')
        elif section:
            section.append(fields)
    if section:
        yield section


def check(package):
    seen, identities, devices = set(), {}, []
    budget = 16 * 1024 * 1024
    for entry in package.infolist():
        name = entry.filename
        path = PurePosixPath(name)
        if (name in seen or name != entry.orig_filename or path.is_absolute() or '..' in path.parts
                or '\\' in name or str(path) != name.removesuffix('/')):
            raise Blocked('Ambiguous ZIP member names')
        seen.add(name)
        if name not in PROPS and not INIT.fullmatch(name):
            continue
        budget -= entry.file_size
        if budget < 0 or entry.file_size > 1024 * 1024 or stat.S_ISLNK(entry.external_attr >> 16):
            raise Blocked('Oversized or linked init or property input')
        text = package.read(entry).decode('utf-8')
        if name in PROPS:
            if '\x00' in text:
                raise Blocked('Invalid vendor property input')
            for line in text.splitlines():
                key, _, value = line.partition('=')
                if key.strip() == 'ro.product.vendor.device':
                    devices.append(value.strip())
            continue
        for header, *options in sections(text):
            _, service, executable, *_ = header
            interfaces = [word for row in options if row[0] == 'interface' for word in row[1:]]
            # The framework Gatekeeper client coexists with the vendor HAL.
            if (service == 'gatekeeperd' and executable == '/system/bin/gatekeeperd'
                    and not any('android.hardware.' in word for word in interfaces)):
                continue
            if not any(HAL.search(word) for word in (service, executable, *interfaces)):
                continue
            if (service not in SERVICES or executable != SERVICES[service] or
                    any(HAL.search(word) and service.split('-')[0] not in word.lower() for word in interfaces)):
                raise Blocked('Unrecognized or competing Keymaster or Gatekeeper declaration')
            if service in identities or any(row[0] == 'override' for row in options):
                raise Blocked(f'{service} duplicate or override')
            if not name.startswith(('VENDOR/etc/init/', 'ODM/etc/init/', 'VENDOR/odm/etc/init/')):
                raise Blocked(f'{service} outside vendor or ODM init')
            users = [row[1:] for row in options if row[0] == 'user']
            groups = [row[1:] for row in options if row[0] == 'group']
            if len(users) != 1 or len(groups) != 1 or not groups[0]:
                raise Blocked(f'{service} missing or ambiguous identity')
            if users[0] not in (['system'], ['1000']):
                raise Blocked(f'{service} expected system UID')
            primary, *extra = groups[0]
            if primary not in ('system', '1000') or extra not in ([], ['drmrpc'], ['1026']):
                raise Blocked(f'{service} group list outside the supported reference profile')
            identities[service] = bool(extra)
    if devices != ['tulip']:
        raise Blocked('Expected one Tulip vendor device property')
    for service in SERVICES:
        if service not in identities:
            raise Blocked(f'{service} missing')
    return identities


def main(args):
    if len(args) != 1:
        print('Usage: python3 -IB check-services.py TARGET_FILES.zip', file=sys.stderr)
        return 2
    try:
        with ZipFile(args[0]) as package:
            identities = check(package)
    except Blocked as exc:
        print(f'BLOCKED — {exc}', file=sys.stderr)
        return 1
    except Exception:
        # ZIP, decompression and decoding failures can contain source data.
        print('BLOCKED — unreadable target-files ZIP or init input', file=sys.stderr)
        return 1
    for service in SERVICES:
        extra = 'present' if identities[service] else 'absent'
        match = 'matches reference' if identities[service] == (service == 'keymaster-3-0') else 'differs from reference'
        print(f'{service} declares system UID and primary GID, supplementary drmrpc {extra} ({match})')
    print('Declared identities satisfy the driver UID and reference owner checks only.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
