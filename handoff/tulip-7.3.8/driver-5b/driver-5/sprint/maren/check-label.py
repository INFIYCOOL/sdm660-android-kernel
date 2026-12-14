"""Check the generic board selection and public tee_device source evidence offline."""
import argparse
from pathlib import Path
import re
import subprocess


def boards(android):
    base = 'device/generic/sdm660'
    policy = f'{base}/tulip/sepolicy'
    for product in ('tulip', 'tulip_demo', 'whyred'):
        device = product.split('_')[0]
        source = (f'include {base}/{device}/BoardConfig.mk\n'
                  '$(info DIRS $(BOARD_SEPOLICY_DIRS) $(BOARD_VENDOR_SEPOLICY_DIRS))\n'
                  'check: ;\n')
        result = subprocess.run(['make', '-s', '-f', '-', 'check', 'TULIP_SELINUX_ENFORCING=true',
                                 'TARGET_PRODUCT=' + product], cwd=android, input=source,
                                text=True, stdout=subprocess.PIPE, check=True)
        dirs, = [line.split()[1:] for line in result.stdout.splitlines() if line.startswith('DIRS ')]
        count = [Path(d) for d in dirs].count(Path(policy))
        if count != int(device == 'tulip'):
            raise ValueError(f'Unexpected {policy} selection for {product} ({count})')
        print(f'{product} selects {policy} {count} time(s)')
    if not (android / policy / 'file_contexts').is_file():
        raise ValueError(f'Missing {policy}/file_contexts')


def declaration(public):
    files = sorted(public.glob('*.te'))
    if not files:
        raise ValueError(f'No public *.te sources in {public}. Supply the matching Android sepolicy tree.')
    hits = []
    for path in files:
        text = re.sub(r'#.*', '', path.read_text())
        for match in re.finditer(r'(?m)^[ \t]*type\s+tee_device\b([^;]*);', text):
            before = text[:match.start()]
            if before.count('`') != before.count("'") or before.count('(') != before.count(')'):
                raise ValueError(f'Check conditional declaration in {path} in the generated public policy')
            attrs = [item.strip() for item in match[1].split(',')]
            if attrs[0] or 'dev_type' not in attrs or not all(re.fullmatch(r'\w+', a) for a in attrs[1:]):
                raise ValueError(f'Expected explicit dev_type on tee_device in {path}')
            hits.append((path, before.count('\n') + 1))
    if len(hits) != 1:
        raise ValueError(f'Expected one public tee_device declaration in {public}, found {len(hits)}')
    return hits[0]


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('android', type=Path, help='port android/ directory')
    parser.add_argument('sepolicy', type=Path, help='matching Android system/sepolicy directory')
    parser.add_argument('--api', help='use prebuilts/api/VERSION/public when the build selects that snapshot')
    args = parser.parse_args()
    root = args.sepolicy
    if args.api:
        if not re.fullmatch(r'\d+(?:\.\d+)?', args.api):
            parser.error('Expected a numeric policy API version')
        root = root / 'prebuilts/api' / args.api
    try:
        boards(args.android)
        path, line = declaration(root / 'public')
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'BLOCKED — {exc}\n')
    print(f'Public tee_device declaration with dev_type at {path}:{line}. Verify the compiled policy separately.')
