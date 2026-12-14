"""Check Tulip's HIDL pair in target-files or a selected merged device manifest."""
import argparse
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

BASE = 'VENDOR/etc/vintf/manifest.xml'
MANIFEST = re.compile(r'(?:VENDOR|ODM|VENDOR/odm)/etc/vintf/manifest(?:\.xml|/[^/]+\.xml)')
ALTERNATE = re.compile(r'(?:VENDOR|ODM|VENDOR/odm)/(?:etc/vintf/manifest_[^/]+|manifest(?:_[^/]+)?)\.xml')
HALS = {
    'android.hardware.keymaster': ('3.0', 'IKeymasterDevice', 'default'),
    'android.hardware.gatekeeper': ('1.0', 'IGatekeeper', 'default'),
}


class Blocked(Exception):
    pass


def values(node, tag):
    return [(child.text or '').strip() for child in node.findall(tag)]


def declarations(data):
    text = data.decode('utf-8-sig')
    if '<!DOCTYPE' in text or '<!ENTITY' in text or '\x00' in text:
        raise Blocked('unsupported manifest encoding or DTD')
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise Blocked('malformed packaged VINTF manifest') from None
    if root.tag != 'manifest' or root.get('type') != 'device':
        raise Blocked('expected device manifest')
    for hal in root.findall('hal'):
        names = values(hal, 'name')
        if len(names) != 1:
            raise Blocked('ambiguous HAL name')
        name = names[0]
        if name not in HALS:
            continue
        if hal.get('override', 'false') != 'false':
            raise Blocked(f'{name} override requires libvintf selection')
        if hal.get('format', 'hidl') != 'hidl' or values(hal, 'transport') != ['hwbinder']:
            raise Blocked(f'{name} expected HIDL over hwbinder')
        version, interface, instance = HALS[name]
        fq = values(hal, 'fqname')
        versions = values(hal, 'version')
        interfaces = hal.findall('interface')
        if fq:
            valid = fq == [f'@{version}::{interface}/{instance}'] and not versions and not interfaces
        else:
            valid = (versions == [version] and len(interfaces) == 1 and
                     values(interfaces[0], 'name') == [interface] and
                     values(interfaces[0], 'instance') == [instance] and
                     not interfaces[0].findall('regex-instance'))
        if not valid:
            raise Blocked(f'{name} unexpected or ambiguous version, interface or instance')
        yield name


def verify_pair(documents):
    found = set()
    for data in documents:
        for name in declarations(data):
            if name in found:
                raise Blocked(f'{name} duplicate declaration')
            found.add(name)
    for name in HALS:
        if name not in found:
            raise Blocked(f'{name} missing from device manifest inputs')
    return found


def check(package):
    seen, documents, devices = set(), [], []
    budget = 16 * 1024 * 1024
    for entry in package.infolist():
        member = entry.filename
        path = PurePosixPath(member)
        if (member in seen or member != entry.orig_filename or path.is_absolute() or '..' in path.parts
                or '\\' in member or str(path) != member.removesuffix('/')):
            raise Blocked('ambiguous ZIP membership')
        seen.add(member)
        if ALTERNATE.fullmatch(member):
            raise Blocked('legacy or SKU manifest requires libvintf selection')
        prop = member in ('VENDOR/build.prop', 'VENDOR/etc/build.prop')
        if not prop and not MANIFEST.fullmatch(member):
            continue
        budget -= entry.file_size
        if budget < 0 or entry.file_size > 4 * 1024 * 1024 or stat.S_ISLNK(entry.external_attr >> 16):
            raise Blocked('oversized or linked VINTF input')
        data = package.read(entry)
        if prop:
            devices.extend(line.partition('=')[2].strip() for line in data.decode().splitlines()
                           if line.partition('=')[0].strip() == 'ro.product.vendor.device')
            continue
        documents.append(data)
    if devices != ['tulip']:
        raise Blocked('expected one Tulip vendor identity')
    if BASE not in seen:
        raise Blocked('missing vendor base manifest')
    return verify_pair(documents)


def main(args):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='Tulip target-files ZIP or, with --merged, selected XML')
    parser.add_argument('--merged', action='store_true', help='inspect a single merged device XML, without product identification')
    options = parser.parse_args(args)
    try:
        if options.merged:
            with options.input.open('rb') as stream:
                data = stream.read(4 * 1024 * 1024 + 1)
            if len(data) > 4 * 1024 * 1024:
                raise Blocked('oversized merged manifest')
            verify_pair([data])
        else:
            with ZipFile(options.input) as package:
                check(package)
    except Blocked as exc:
        parser.exit(1, f'BLOCKED — {exc}\n')
    except Exception:
        parser.exit(1, 'BLOCKED — unreadable manifest or target-files input\n')
    if options.merged:
        print('Single XML inspected. Its product and build identity are unverified.')
    print('Inputs declare Keymaster 3.0 and Gatekeeper 1.0 once each over hwbinder.')
    print('Android VINTF validation and service registration remain separate checks.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
