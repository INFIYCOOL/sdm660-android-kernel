"""Emit a standalone patch for the pinned AOSP system/core reference."""
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
INIT = '6cb3624633c823f3dfd37700ac7adebb9c47c7f808dbdfde267b24e0deb7fd1f'
RNG = '61c59641cef51f8030827def545bb17c489f0f306589e82992e7c7b6dd11e15b'
ENABLE = '#if defined(TULIP_RNG_WINDOW) && TULIP_RNG_WINDOW == 1\n'


def pinned(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise SystemExit('Unexpected source revision')
    return data.decode('utf-8')


def generate(source):
    original = pinned(source, INIT)
    rng = pinned(HERE.parents[1] / 'elara/rng/rng.c', RNG)
    # Reuse the provider and platform parsers, without the CLI or process-wide
    # strtok state. Keep the adapted code private to this translation unit.
    helpers = rng[rng.index('#define HWRNG'):rng.index('int main(')]
    helpers = helpers.replace('char *name = NULL;', 'char *name = NULL, *cursor = NULL;')
    helpers = helpers.replace('strtok(', 'strtok_r(').replace(', SPACE)', ', SPACE, &cursor)')
    for name in ('HWRNG', 'DEVICES', 'PREFIX', 'SPACE'):
        helpers = helpers.replace(name, 'TULIP_RNG_' + name)
        helpers += '#undef TULIP_RNG_' + name + '\n'
    header = (HERE / 'window.h.in').read_text().replace('/* ELARA_HELPERS */', helpers)
    edited = original.replace('using android::base::boot_clock;',
                              ENABLE + '#include "tulip_rng_window.h"\n#endif\n\n'
                              'using android::base::boot_clock;')
    edited = edited.replace('    if (!LoadKernelModules(boot_mode, want_console,\n'
                            '                           want_parallel, module_count)) {',
                            '    const bool modules_ok = LoadKernelModules(boot_mode, want_console,\n'
                            '                                              want_parallel, module_count);\n'
                            '    if (!modules_ok) {')
    anchor = '    MaybeResumeFromHibernation(bootconfig);'
    edited = edited.replace(anchor, ENABLE + '''    if (modules_ok && module_count > 0 && boot_mode == BootMode::NORMAL_MODE) {
        tulip_rng_window::Report();
    }
#endif

''' + anchor)
    for name, before, after in [('first_stage_init.cpp', original, edited),
                                ('tulip_rng_window.h', '', header)]:
        path = 'init/' + name
        yield f'diff --git a/{path} b/{path}\n'
        if not before:
            yield 'new file mode 100644\n'
        yield from unified_diff(before.splitlines(True), after.splitlines(True),
                                'a/' + path if before else '/dev/null', 'b/' + path)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Usage: make-patch.py FIRST_STAGE_INIT.cpp')
    sys.stdout.writelines(generate(Path(sys.argv[1])))
