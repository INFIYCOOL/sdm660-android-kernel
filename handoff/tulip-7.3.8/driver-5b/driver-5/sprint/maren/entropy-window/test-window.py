"""Apply the standalone patch in a private tree and exercise its loader block."""
import hashlib
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PATCH = HERE / 'tulip-rng-window.patch'
REFERENCE = Path(sys.argv[1]) if len(sys.argv) == 2 else None
MODULES = ('rng_core', 'arm_smccc_trng', 'qcom_rng')
DISKS = ('ro', 'mmcblk0p5/ro', 'mmcblk0p53/ro', 'mmcblk0p60/ro', 'mmcblk0p64/ro', 'mmcblk0p61/ro')


def host_source():
    # Exact context at 50-55 and 443-463 of the saved first-stage reference.
    return '\n' * 49 + '''#include "snapuserd_transition.h"
#include "switch_root.h"
#include "util.h"

using android::base::boot_clock;

''' + '\n' * (443 - 56) + '''    boot_clock::time_point module_start_time = boot_clock::now();
    int module_count = 0;
    BootMode boot_mode = GetBootMode(cmdline, bootconfig);
    if (!LoadKernelModules(boot_mode, want_console,
                           want_parallel, module_count)) {
        if (want_console != FirstStageConsoleParam::DISABLED) {
            LOG(ERROR) << "Failed to load kernel modules, starting console";
        } else {
            LOG(FATAL) << "Failed to load kernel modules";
        }
    }
    if (module_count > 0) {
        auto module_elapse_time = std::chrono::duration_cast<std::chrono::milliseconds>(
                boot_clock::now() - module_start_time);
        setenv(kEnvInitModuleDurationMs, std::to_string(module_elapse_time.count()).c_str(), 1);
        LOG(INFO) << "Loaded " << module_count << " kernel modules took "
                  << module_elapse_time.count() << " ms";
    }

    MaybeResumeFromHibernation(bootconfig);

'''


def run(folder, *args):
    return subprocess.run(args, cwd=folder, env={**os.environ, 'TMPDIR': str(folder)},
                          text=True, capture_output=True, timeout=30)


def patch(folder, reverse=False):
    result = run(folder, 'patch', '--batch', '--fuzz=0', '-p1', '-R' if reverse else '-N',
                 '-i', PATCH)
    if result.returncode or 'offset' in result.stdout:
        raise RuntimeError(result.stdout + result.stderr)


class Window(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(dir=HERE)
        cls.addClassCleanup(tmp.cleanup)
        cls.work = Path(tmp.name)
        init = cls.work / 'init'
        init.mkdir()
        source = init / 'first_stage_init.cpp'
        if REFERENCE:
            generator = runpy.run_path(str(HERE / 'make-patch.py'))
            if ''.join(generator['generate'](REFERENCE)).encode() != PATCH.read_bytes():
                raise RuntimeError('patch regeneration mismatch')
            original = REFERENCE.read_bytes()
            print('Verified full AOSP source and reproducible patch', hashlib.sha256(original).hexdigest())
        else:
            original = host_source().encode()
        source.write_bytes(original)
        patch(cls.work)
        text = source.read_text()
        include = text[text.index('#if defined(TULIP_RNG_WINDOW)'):text.index('using android::base::boot_clock;')]
        start = text.index('    boot_clock::time_point module_start_time')
        end = text.index('    MaybeResumeFromHibernation(bootconfig);', start)
        block = text[start:text.index('\n', end)]
        mock = (HERE / 'mock.cpp').read_text()
        (init / 'test.cpp').write_text(mock.replace('// INSERT_INCLUDE', include + 'using android::base::boot_clock;')
                                     .replace('    // INSERT_MODULE_BLOCK', block))
        for target, flags in [('off', []), ('on', ['-DTULIP_RNG_WINDOW=1'])]:
            result = run(cls.work, os.environ.get('CXX', 'c++'), '-std=c++17', '-O2', '-Wall',
                         '-Wextra', '-Werror', *flags, 'init/test.cpp', '-Wl,--wrap=open',
                         '-Wl,--wrap=openat', '-o', target)
            if result.returncode:
                raise RuntimeError(result.stderr)
        patch(cls.work, reverse=True)
        if source.read_bytes() != original or (init / 'tulip_rng_window.h').exists():
            raise RuntimeError('reverse patch failed')

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=self.work)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bus = self.root / 'bus/platform/devices'
        self.bus.mkdir(parents=True)
        for module in MODULES:
            self.put(f'module/{module}/initstate', 'live\n')
        for disk in DISKS:
            self.put('block/mmcblk0/' + disk, '1\n')
        self.available = self.put('class/misc/hw_random/rng_available', 'SYNTHETIC_PROVIDER\n')
        self.current = self.put('class/misc/hw_random/rng_current', 'SYNTHETIC_PROVIDER\n')

    def put(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)
        return path

    def check(self, fields=None, *, mode='normal', binary='on', skip=None):
        reads = '3' if fields else '0' if skip else '-1'
        result = run(self.work, self.work / binary, self.root, mode, reads)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        self.assertNotIn('SYNTHETIC', result.stdout)
        lines = [s for s in result.stdout.splitlines() if 'tulip-rng' in s]
        if fields:
            self.assertEqual(len(lines), 1)
            match = re.fullmatch(r'INFO tulip-rng-v1 phase=post-modules begin_us=(\d+) end_us=(\d+) '
                                 r'availability=(\w+) selection=(\w+) smccc_platform=(\w+) smccc_binding=(\w+)', lines[0])
            self.assertIsNotNone(match, lines)
            self.assertLessEqual(int(match[1]), int(match[2]))
            self.assertEqual(match.groups()[2:], tuple(fields.split()))
            self.assertLess(result.stdout.index('Loaded 17'), result.stdout.index('tulip-rng'))
        else:
            self.assertEqual(lines, ['INFO tulip-rng-v1 skipped=' + skip] if skip else [])
        return result.stdout

    def test_default_off(self):
        self.check(binary='off')

    def test_load_failures(self):
        self.assertIn('ERROR Failed to load kernel modules, starting console', self.check(mode='failed'))
        self.assertIn('FATAL Failed to load kernel modules', self.check(mode='fatal'))
        self.check(mode='empty')

    def test_other_boot_modes(self):
        self.check(mode='recovery')
        self.check(mode='charger')

    def test_all_modules_must_be_live(self):
        for module in MODULES:
            path = self.root / 'module' / module / 'initstate'
            path.unlink()
            self.check(skip='modules-unconfirmed')
            for bad in ('coming\n', 'going\n', 'live\nextra'):
                path.write_text(bad)
                self.check(skip='modules-unconfirmed')
            path.write_text('live\n')

    def test_storage_guard(self):
        for disk in DISKS:
            path = self.put('block/mmcblk0/' + disk, '0\n')
            self.check(skip='read-only-unconfirmed')
            path.unlink()
            self.check(skip='read-only-unconfirmed')
            path.write_text('1\n')

    def test_missing_root(self):
        self.root /= 'absent'
        self.check(skip='sysfs-unavailable')

    def test_registration_states(self):
        self.available.write_text('\n')
        self.current.write_text('none\n')
        self.check('none none absent none')
        dev = self.bus / 'smccc_trng.0'
        dev.mkdir()
        self.check('none none present unbound')
        (dev / 'driver').symlink_to(self.root / 'module/arm_smccc_trng')
        self.check('none none present bound')
        (self.bus / 'smccc_trng.1').mkdir()
        self.check('none none present mixed')

    def test_selected_and_parallel(self):
        self.check('listed selected absent none')
        self.check('listed selected absent none', mode='parallel')
        self.current.write_text('other\n')
        self.check('listed inconsistent absent none')

    def test_unreadable_evidence(self):
        self.check('denied denied denied unknown', mode='denied')
        self.bus.rmdir()
        self.current.unlink()
        self.available.write_bytes(b'x' * 4096)
        self.check('error missing missing unknown')


if __name__ == '__main__':
    if len(sys.argv) > 2:
        raise SystemExit('Usage: test-window.py [FIRST_STAGE_INIT.cpp]')
    unittest.main(argv=sys.argv[:1], verbosity=2)
