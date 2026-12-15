#!/usr/bin/env python3
"""Offline userspace comparison. Optional argument is the saved Xiaomi qseecom.c."""
import hashlib
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2] / 'kernel-base/drivers/firmware/qcom/qcom_scm.c'


def read_pinned(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise SystemExit(f'Unexpected digest for {path.name}')
    return data.decode()


def check_xiaomi(source):
    case = source.split('case QSEOS_LOAD_SERV_IMAGE_COMMAND: {', 1)[1].split('break;', 1)[0]
    if ('smc_id = TZ_OS_LOAD_SERVICES_IMAGE_ID;' not in case or
            'desc.arginfo = TZ_OS_LOAD_SERVICES_IMAGE_ID_PARAM_ID;' not in case):
        raise ValueError('service image selectors')
    if not re.search(r'^#define QSEE_VERSION_40\s+0x1000000\b', source, re.M):
        raise ValueError('request width threshold')
    _, guard, branches = case.partition('if (qseecom.qsee_version < QSEE_VERSION_40) {')
    narrow, otherwise, wide = branches.partition('} else {')
    if not guard or not otherwise:
        raise ValueError('request width selection')
    for branch, req in ((narrow, 'req'), (wide, 'req_64bit')):
        fields = re.findall(r'desc\.args\[(\d+)\] = (\w+)->(\w+);', branch)
        expected = [(str(i), req, field) for i, field in enumerate(('mdt_len', 'img_len', 'phy_addr'))]
        if fields != expected:
            raise ValueError('argument assignment or order')
    result = re.findall(r'scm_resp->(\w+) = desc.ret\[(\d+)\];', source)
    if result != [('result', '0'), ('resp_type', '1'), ('data', '2')]:
        raise ValueError('response assignment or order')
    body = source.split('static int qseecom_load_commonlib_image(')[-1].split(
        'static int qseecom_unload_commonlib_image(', 1)[0]
    if re.findall(r'case\s+(QSEOS_RESULT_\w+):', body) != [
            'QSEOS_RESULT_SUCCESS', 'QSEOS_RESULT_FAILURE', 'QSEOS_RESULT_INCOMPLETE']:
        raise ValueError('response branches')


def main():
    read_pinned(HERE / 'ref-msm.h', 'f8143d600f0f7ab417f74c46171454862f63df8172aee3067f038f8be626f065')
    read_pinned(HERE / 'ref-scm.h', 'c4e22fe42ebc6e285f8c56fef45bf730766ae90300519ccf16b1aff41aa65758')
    base = read_pinned(BASE, 'd049eb105350e2958dd3c2b91813feafbbf490fbd65960902a30fa9ff82e142e')
    if len(sys.argv) == 2:
        xiaomi = read_pinned(Path(sys.argv[1]), '08fbf68b7da3b79bbe6763c75074d8231a41850046b1335cae2f8c6999e222f0')
        check_xiaomi(xiaomi)
        print('PASS saved Xiaomi selectors, both request widths, response order and result cases', flush=True)
    elif len(sys.argv) > 2:
        raise SystemExit('usage: check-cmnlib.py [path/to/qseecom.c]')
    else:
        print('SKIP external Xiaomi source comparison', flush=True)
    with tempfile.TemporaryDirectory(dir=HERE) as d:
        tmp = Path(d)
        env = {'HOME': d, 'TMPDIR': d, 'PATH': '/usr/bin', 'LC_ALL': 'C'}
        start = base.index('enum qcom_scm_qseecom_result {')
        end = base.index('enum qcom_scm_qseecom_tz_cmd_app {', start)
        (tmp / 'local-enums.h').write_text(base[start:end])
        for cc in ('gcc', 'clang'):
            print(cc, flush=True)
            sp.run([cc, '-I', tmp, '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all', HERE / 'test-cmnlib.c',
                    '-o', tmp / cc], cwd=tmp, env=env, check=True)
            sp.run([tmp / cc], cwd=tmp, env=env, check=True, timeout=10)


if __name__ == '__main__':
    main()
