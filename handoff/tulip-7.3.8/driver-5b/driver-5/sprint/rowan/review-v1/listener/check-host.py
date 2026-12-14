"""Exercise the pinned listener and DMA-BUF source with synthetic kernel primitives."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
LISTENER = 'a25a3a999c16c28bb9242e369932efdc8148c69f1bd83138f0559f8a82d369d1'


def prepare(tree, temp):
    src = tree / 'compat/tulip'
    if hashlib.sha256((src / 'qseecom-listener.h').read_bytes()).hexdigest() != LISTENER:
        raise SystemExit('Review listener fixture against changed source')
    for path, marker in [(src / 'qseecom-buffer.h', 'struct tulip_qsee_slot {'),
                         (src / 'qseecom-listener.h', 'enum tulip_listener_state {'),
                         (HERE / 'qseecom-listener-map.h', 'enum tulip_map_state {')]:
        text = path.read_text()
        with (temp / 'listener-bodies.h').open('a') as out:
            out.write(text[text.index(marker):text.rindex('#endif')])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tree', type=Path)
    tree = parser.parse_args().tree.resolve()
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        temp = Path(tmp)
        prepare(tree, temp)
        for cc in ('gcc', 'clang'):
            sp.run([cc, '-O1', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', '-I', temp, '-I', tree / 'compat/tulip',
                    HERE / 'fixture.c', '-o', temp / cc], env=dict(os.environ, TMPDIR=tmp), check=True)
            sp.run([temp / cc], timeout=10, check=True)
