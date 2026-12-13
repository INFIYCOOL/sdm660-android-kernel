#!/usr/bin/env python3
"""Prepare a Tulip-only AOSP kernel input ZIP from a verified Neutron build."""
import argparse
import hashlib
from pathlib import Path
import runpy
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
STAGE = runpy.run_path(str(ROOT / 'scripts/stage-tulip-early-modules.py'))
PREFIX = 'device/generic/sdm660/shared/prebuilt-kernel/android-mainline/'
CONFIG = 'sdm660_android_defconfig.built'
PANELS = ('sdm636-xiaomi-tulip.dtb', 'sdm636-xiaomi-tulip-shenchao.dtb')


def package(artifact, dest):
    if dest.exists():
        raise FileExistsError(dest)
    STAGE['verify_artifact'](artifact, (*PANELS, CONFIG))
    subprocess.run(['bash', ROOT / 'scripts/check-tulip-storage.sh', artifact / CONFIG], check=True)
    for panel in PANELS:
        if (artifact / panel).read_bytes() != (ROOT / 'dtbs' / panel).read_bytes():
            raise ValueError(f'{panel}: does not match the current native product DTB')
    names = (STAGE['DEVICE'] / 'modules.all').read_text().split()
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        work = Path(tmp)
        # Use exactly the dependency closure and signature-preserving extraction
        # tested by the virtual guest. Android builds its own depmod indexes.
        STAGE['stage'](artifact, work, qemu_vendor=True)
        modules, = (work / 'lib/modules').iterdir()
        selected = {n + '.ko' for n in names}
        if {p.name for p in modules.glob('*.ko')} != selected:
            raise ValueError('unexpected module payload')
        items = {PREFIX + p: artifact / p for p in ('Image.gz', *PANELS)}
        items.update({PREFIX + 'modules/' + n: modules / n for n in sorted(selected)})
        items['build-info/' + CONFIG] = artifact / CONFIG
        archive = work / 'build.zip'
        sums = []
        with zipfile.ZipFile(archive, 'x', zipfile.ZIP_DEFLATED, compresslevel=3) as z:
            for name, path in items.items():
                content = path.read_bytes()
                if name.endswith('.ko') and not content.endswith(b'~Module signature appended~\n'):
                    raise ValueError(f'{name}: missing module signature trailer')
                sums.append(f'{hashlib.sha256(content).hexdigest()}  {name}\n')
                z.writestr(name, content)
            z.writestr('SHA256SUMS', ''.join(sums))
        with zipfile.ZipFile(archive) as z:
            if z.testzip() is not None:
                raise ValueError('ZIP check failed')
        dest.hardlink_to(archive)
    print(f'Wrote {len(names)} modules, both native Tulip DTBs, kernel and config to {dest}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('artifact', type=Path)
    parser.add_argument('dest', type=Path)
    args = parser.parse_args()
    try:
        package(args.artifact.resolve(), args.dest.resolve())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Tulip prebuilt package: {error}\n')
