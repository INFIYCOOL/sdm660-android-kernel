"""Produce a single local patch for the selected series and check both replay directions."""
import argparse
import hashlib
import io
from pathlib import Path
import runpy
import subprocess as sp
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
SPRINT = HERE.parent
VERIFY = runpy.run_path(str(SPRINT / 'verify.py'))


def package(repo, output):
    base = VERIFY['BASE']
    patches = [SPRINT / name for name in (SPRINT / 'series').read_text().splitlines() if name]
    archive = sp.check_output(['git', '--no-optional-locks', 'archive', base, *VERIFY['PATHS']], cwd=repo)
    with tempfile.TemporaryDirectory(dir=HERE) as temp:
        tree = Path(temp) / 'port'
        tree.mkdir()
        with tarfile.open(fileobj=io.BytesIO(archive)) as files:
            files.extractall(tree, filter='data')
        env = {'PATH': '/usr/bin', 'HOME': temp, 'TMPDIR': temp, 'GIT_CONFIG_NOSYSTEM': '1',
               'GIT_DIR': str(Path(temp) / 'private.git'), 'GIT_WORK_TREE': str(tree)}

        def git(*args, data=None):
            return sp.run(['git', '-c', 'core.whitespace=-space-before-tab', *args], cwd=tree,
                          env=env, input=data, stdout=sp.PIPE, check=True).stdout

        original = VERIFY['snapshot'](tree)
        git('init', '-q', '--object-format=sha1')
        git('add', '-f', '--all', '.')
        baseline = git('write-tree').decode().strip()
        for patch in patches:
            git('apply', '--index', '--whitespace=error-all', patch)
        expected = VERIFY['snapshot'](tree)
        delta = git('diff', '--cached', '--binary', '--full-index', '--no-renames', baseline, '--')
        if not delta or b'GIT binary patch' in delta:
            raise SystemExit('Expected a text-only integration patch')
        for reverse, snapshot in ((True, original), (False, expected), (True, original)):
            flags = ['--reverse'] if reverse else ['--whitespace=error-all']
            git('apply', '--index', *flags, '-', data=delta)
            if VERIFY['snapshot'](tree) != snapshot:
                raise SystemExit('Combined patch differs from the original or selected series')
    digest = hashlib.sha256(delta).hexdigest()
    if output.exists():
        if output.read_bytes() != delta:
            raise SystemExit('Existing package differs. Use a new output name.')
    else:
        with output.open('xb') as stream:
            stream.write(delta)
    print(f'PASS {len(patches)} patches on {base}, exact forward and reverse replay')
    print(f'{digest}  {output.name}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo', type=Path)
    parser.add_argument('--output', type=Path, default=HERE / 'tulip-5b-integration.patch')
    args = parser.parse_args()
    package(args.repo.resolve(), args.output)
