"""Check extracted Tulip firmware against the loaders before staging a set."""
import argparse
import filecmp
from pathlib import Path
import os
import re
import shutil
import struct


def headers(path):
    # Each record is (type, offset, file size, memory size, flags).
    with path.open('rb') as f:
        head = f.read(64)
        if len(head) < 52 or head[:4] != b'\x7fELF' or head[5:7] != b'\x01\x01':
            raise ValueError(f'{path.name}: expected little-endian ELF')
        bits = head[4]
        if bits == 1:
            start, = struct.unpack_from('<I', head, 28)
            stride, count = struct.unpack_from('<HH', head, 42)
            layout = struct.Struct('<8I')
        elif bits == 2 and len(head) == 64:
            start, = struct.unpack_from('<Q', head, 32)
            stride, count = struct.unpack_from('<HH', head, 54)
            layout = struct.Struct('<II6Q')
        else:
            raise ValueError(f'{path.name}: unsupported ELF class')
        if (stride != layout.size or not 1 <= count <= 100 or start < (52 if bits == 1 else 64)
                or start + count * stride > path.stat().st_size):
            raise ValueError(f'{path.name}: invalid ELF program header table')
        f.seek(start)
        records = []
        for _ in range(count):
            p = layout.unpack(f.read(stride))
            records.append((p[0], p[1], p[4], p[5], p[6]) if bits == 1 else
                           (p[0], p[2], p[5], p[6], p[1]))
    return bits, records


def segments(header, secure):
    bits, records = headers(header)
    size = header.stat().st_size
    required = {}
    if secure:
        # Vendor QSEECom concatenates b00 through b(e_phnum - 1) after
        # the MDT, including the header and hash segments.
        required = {i: r[2] for i, r in enumerate(records)}
        if not any(required.values()):
            raise ValueError(f'{header.name}: empty QSEECom payload')
        # The common library is fetched via firmware_class. Its kernel file
        # reader rejects zero-byte files, even if the MDT declares that size.
        if header.stem in ('cmnlib', 'cmnlib64') and 0 in required.values():
            raise ValueError(f'{header.name}: empty common-library segment')
        # img_len and mdt_len remain 32-bit even for an ELF64 trusted app.
        # Check before reading or copying any large segment.
        if size + sum(required.values()) > 0xffffffff:
            raise ValueError(f'{header.name}: image exceeds QSEECom 32-bit length')
    else:
        if bits != 1 or records[0][0] == 1 or not 0 < records[0][2] <= size:
            raise ValueError(f'{header.name}: invalid Qualcomm metadata header')
        hashes = [i for i, r in enumerate(records) if r[4] & (7 << 24) == 2 << 24]
        if not hashes or hashes[0] == 0:
            raise ValueError(f'{header.name}: missing Qualcomm hash segment')
        index = hashes[0]
        _, offset, length, _, _ = records[index]
        if not length:
            raise ValueError(f'{header.name}: empty hash segment')
        if records[0][2] + length != size and offset + length > size:
            required[index] = length
        split = any(r[2] and r[1] + r[2] > size for r in records)
        loads = 0
        for i, (kind, offset, length, memory, _) in enumerate(records):
            if kind != 1 or i in hashes or not memory:
                continue
            loads += 1
            if length > memory:
                raise ValueError(f'{header.name}: segment {i} exceeds memory size')
            # q6v5 MSS decides per segment, PAS and Venus use the MDT-wide flag.
            external = offset >= size if header.stem == 'modem' else split
            if length and external:
                required[i] = length
            elif length and offset + length > size:
                raise ValueError(f'{header.name}: truncated inline segment {i}')
        if not loads:
            raise ValueError(f'{header.name}: no loadable segments')
    files = [header]
    for i, length in required.items():
        part = header.with_suffix(f'.b{i:02d}')
        if part.is_symlink() or not part.is_file() or part.stat().st_size != length:
            raise ValueError(f'{part}: expected {length} bytes alongside {header.name}')
        files.append(part)
    return bits, files


def stage(paths, out):
    sources = {}
    patches, nv = set(), set()
    for p in paths:
        if p.name.startswith(('crbtfw', 'crnv')):
            # Tulip needs the plain NVM. btqca can additionally select the
            # same ROM's 'u' NVM by controller SoC ID at runtime.
            if match := re.fullmatch(r'crbtfw([0-9a-f]{2})\.tlv', p.name):
                patches.add(match[1])
            elif match := re.fullmatch(r'crnv([0-9a-f]{2})(u?)\.bin', p.name):
                if not match[2]:
                    nv.add(match[1])
            else:
                continue
            if not p.stat().st_size:
                raise ValueError(f'empty Bluetooth firmware {p.name}')
            if p.name in sources and filecmp.cmp(p, sources[p.name], shallow=False):
                continue
        if p.name in sources:
            raise ValueError(f'ambiguous firmware source for {p.name}: select one stock dump')
        sources[p.name] = p
    missing = 0
    # The SDM636 ADSP uses the binary SMGR registry. Prefer the board-specific
    # file just as qcom_sns_reg_load_firmware() does. Keep it local to the build.
    registry = sources.get('sns.reg-xiaomi,tulip', sources.get('sns.reg'))
    if registry is None:
        print('MISSING  Tulip sensor registry sns.reg')
        missing += 1
    else:
        # The pinned driver's last group (3400) starts at 0x6100, spans
        # 0x1c bytes and requires offset + length strictly below fw->size.
        if registry.stat().st_size <= 0x611c:
            raise ValueError('sns.reg: truncated SMGR registry')
        directory = out / 'qcom/sensors'
        directory.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(registry, directory / 'sns.reg-xiaomi,tulip')
    if patches or nv:
        if not patches & nv:
            raise ValueError('no matching WCN3990 Bluetooth patch and NVM ROM version')
        (out / 'qca').mkdir(exist_ok=True)
        for rom in sorted(patches & nv):
            for name in (f'crbtfw{rom}.tlv', f'crnv{rom}.bin'):
                shutil.copyfile(sources[name], out / 'qca' / name)
            variant = f'crnv{rom}u.bin'
            if variant in sources:
                shutil.copyfile(sources[variant], out / 'qca' / variant)
    else:
        print('MISSING  WCN3990 Bluetooth firmware')
        missing += 1
    apps = ('keymaster', 'keymaster64', 'gatekeeper')
    for name in ('modem', 'adsp', 'venus', 'cmnlib', 'cmnlib64', *apps):
        secure = name not in ('modem', 'adsp', 'venus')
        header = sources.get(name + '.mdt')
        if not header:
            if not secure:
                print(f'MISSING  {name}.mdt')
                missing += 1
            continue
        bits, files = segments(header, secure)
        if name in ('cmnlib', 'cmnlib64') and bits != (2 if name == 'cmnlib64' else 1):
            raise ValueError(f'{name}: unexpected library ELF class')
        if name in apps:
            # The reference Keymaster loader knows both filenames. Determine
            # library compatibility from the ELF class, not the filename.
            library = 'cmnlib64' if bits == 2 else 'cmnlib'
            if library + '.mdt' not in sources:
                raise ValueError(f'{name}: missing matching {library}.mdt')
        dest = out / 'qcom/venus-4.4' if name == 'venus' else out
        dest.mkdir(parents=True, exist_ok=True)
        for item in files:
            shutil.copyfile(item, dest / item.name)
        print(f'{name}: ELF{bits * 32}, {len(files) - 1} external segments')
    amps = ['tas2557_uCDSP.bin', 'tas2557_pg1p0_uCDSP.bin']
    if not any(n in sources for n in amps):
        missing += 1
        print('MISSING  TAS2557 amplifier DSP firmware')
    for name in amps:
        if name in sources:
            with sources[name].open('rb') as f:
                data = f.read(104)
            if len(data) < 104 or not data.startswith(b'5552'):
                raise ValueError(f'{name}: invalid TAS2557 header')
            shutil.copyfile(sources[name], out / name)
    return missing


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('missing', type=Path)
    args = parser.parse_args()
    try:
        files = [Path(os.fsdecode(p)) for p in args.manifest.read_bytes().split(b'\0') if p]
        args.missing.write_text(str(stage(files, args.output)))
    except (OSError, ValueError, struct.error) as error:
        parser.exit(1, f'Tulip firmware: {error}\n')
