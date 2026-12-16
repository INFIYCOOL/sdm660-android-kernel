"""Stage just the Android 16 r1 DragonBoard Mesa libraries and their notice."""
import argparse
import hashlib
import io
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
SHA512 = ('5d3f5e7336c505c80f7b8d10d44bb29a6b50bfb42a4d4eab091f8e328c981ccd'
          '03c5c3613c66c35c8f64983d64fba13ccc7c84441131185e94220132b9405573')
PREFIX = 'vendor/linaro/shared/20250311/mesa_prebuilt/'
FILES = {'LICENSE'} | {arch + '/' + name for arch in ('lib', 'lib64') for name in (
    'libgallium_dri.so', 'egl/libEGL_mesa.so', 'egl/libGLESv1_CM_mesa.so', 'egl/libGLESv2_mesa.so')}


def libraries(archive):
    # Authenticate the exact bytes being parsed. Never execute the bundled shell script.
    if hashlib.sha512(archive).hexdigest() != SHA512:
        raise ValueError('Expected the Android 16 r1 Linaro 20250311 archive')
    with tarfile.open(fileobj=io.BytesIO(archive), mode='r:gz') as package:
        script = package.extractfile('extract-linaro_devices-20250311.sh')
        # The pinned self-extractor uses tail -n +24. Skip the header only.
        for _ in range(23):
            script.readline()
        with tarfile.open(fileobj=script, mode='r|gz') as payload:
            for item in payload:
                if item.isfile() and item.name.startswith(PREFIX) and item.name[len(PREFIX):] in FILES:
                    yield item.name[len(PREFIX):], payload.extractfile(item).read()


def stage(entries, output):
    if output.exists():
        raise FileExistsError(f'{output} already exists')
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        dest = Path(tmp) / 'prebuilt'
        pending = FILES.copy()
        for name, data in entries:
            if name not in pending:
                raise ValueError(f'Unexpected or duplicate Mesa file {name}')
            pending.remove(name)
            path = dest / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            if name == 'LICENSE':
                continue
            if '/egl/' in name:
                # The distributed drivers still carry the platform wrapper SONAMEs.
                page = '16384' if name.startswith('lib64/') else '4096'
                subprocess.run(['patchelf', '--page-size', page, '--set-soname', path.name, path],
                               check=True)
            soname = subprocess.check_output(['patchelf', '--print-soname', path], text=True).strip()
            if soname != path.name:
                raise ValueError(f'Unexpected SONAME {soname} for {name}')
        if pending:
            raise ValueError(f'Missing Mesa files {sorted(pending)}')
        shutil.copyfile(HERE / 'Android.bp.in', dest / 'Android.bp')
        dest.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    args = parser.parse_args()
    stage(libraries(args.archive.read_bytes()), HERE / 'prebuilt')
