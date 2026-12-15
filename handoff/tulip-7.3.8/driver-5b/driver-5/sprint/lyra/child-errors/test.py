"""Build and run the two synthetic Linux host configurations in this directory."""

import os
from pathlib import Path
import subprocess
import tempfile


root = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(dir=root) as directory:
    env = dict(os.environ, TMPDIR=directory)
    for flags in ([], ['-DTULIP_CHILD_ERRORS=1']):
        binary = Path(directory) / 'fixture'
        subprocess.run([env.get('CXX', 'c++'), '-std=c++17', '-Wall', '-Wextra', '-Werror',
                        *flags, str(root / 'test-child-errors.cpp'), '-o', binary],
                       check=True, cwd=directory, env=env, timeout=30)
        subprocess.run([binary], check=True, cwd=directory, timeout=5)
