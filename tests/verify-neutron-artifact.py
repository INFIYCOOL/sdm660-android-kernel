"""Verify a downloaded Neutron artifact before packaging the kernel beta."""
import argparse
import hashlib
from pathlib import Path
import runpy
import subprocess
import sys

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
boot = runpy.run_path(str(SCRIPTS / 'verify-bootimg.py'))
PANELS = {'tulip': 'tulip', 'tulip-shenchao': 'tulip-shenchao',
          'whyred-tianma': 'whyred', 'whyred-shenchao': None}
CONFIG = 'sdm660_android_defconfig.built'


def verify_tulip_buttons(dtb):
    nodes = boot['tree_props'](dtb.read_bytes())
    pon = '/soc@0/spmi@800f000/pmic@0/pon@800/'
    # Android 16 Generic.kl maps Linux 114, 115 and 116 to the phone keys.
    for path, code in [(pon + 'pwrkey', 116), (pon + 'resin', 114), ('/gpio-keys/key-volup', 115)]:
        node = nodes.get(path, {})
        if boot['cells'](node.get('linux,code', b'')) != [code]:
            raise ValueError(f'{dtb.name}: expected key {code} at {path}')
        while path:
            if nodes[path].get('status', b'okay\0') not in (b'okay\0', b'ok\0'):
                raise ValueError(f'{dtb.name}: disabled input path {path}')
            path = path.rsplit('/', 1)[0]


def verify(root):
    files = {'Image.gz', 'Image.gz-dtb-tulip', 'modules.tar', CONFIG}
    files.update(f'sdm636-xiaomi-{p}.dtb' for p in PANELS)
    files.update(f'boot-{p}-test.img' for p in PANELS.values() if p)
    for line in (root / 'SHA256SUMS').read_text().splitlines():
        digest, name = line.split()
        if name not in files:
            raise ValueError(f'unexpected or duplicate asset {name}')
        files.remove(name)
        with (root / name).open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
                raise ValueError(f'digest mismatch for {name}')
    if files:
        raise ValueError(f'unverified assets {sorted(files)}')
    config = (root / CONFIG).read_text().splitlines()
    for line in ('CONFIG_CC_IS_CLANG=y', 'CONFIG_SECURITY_SELINUX=y', 'CONFIG_DM_CRYPT=y',
                 'CONFIG_INPUT_EVDEV=y', 'CONFIG_KEYBOARD_GPIO=y', 'CONFIG_INPUT_PM8941_PWRKEY=y',
                 '# CONFIG_TULIP_QSEECOM is not set'):
        if line not in config:
            raise ValueError(f'expected {line}')
    subprocess.run(['bash', SCRIPTS / 'check-tulip-storage.sh', root / CONFIG], check=True)
    subprocess.run([sys.executable, '-I', '-B', SCRIPTS / 'check-tulip-modules.py',
                    root / 'modules.tar'], check=True)
    image = root / 'Image.gz'
    for panel, target in PANELS.items():
        dtb = root / f'sdm636-xiaomi-{panel}.dtb'
        if panel.startswith('tulip'):
            verify_tulip_buttons(dtb)
        board = [0x40008, 0] if panel.startswith('tulip') else [0x30008, 0, 0x10008, 0]
        props = boot['root_props'](dtb.read_bytes())
        for key, expected in [('qcom,board-id', board), ('qcom,msm-id', [0x159, 0])]:
            if boot['cells'](props[key]) != expected:
                raise ValueError(f'{panel} unexpected {key}')
        if panel == 'tulip' and (root / 'Image.gz-dtb-tulip').read_bytes() != image.read_bytes() + dtb.read_bytes():
            raise ValueError('unexpected appended Tulip kernel')
        if target:
            subprocess.run([sys.executable, '-I', '-B', SCRIPTS / 'verify-bootimg.py',
                            root / f'boot-{target}-test.img', '--image', image, '--dtb', dtb,
                            '--test-init', '--expect-page', '4096', '--exact-ids',
                            '--expect-msm-id', '0x159 0', '--expect-board-id',
                            ' '.join(map(hex, board))], check=True)
    print('PASS 11 payload digests, standard configuration, four DTBs and three test images')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('artifact', type=Path)
    verify(parser.parse_args().artifact)
