#!/usr/bin/env python3
"""Exercise the patched PMIC driver callbacks with a simulated worker and motor."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

source = Path(sys.argv[1]).read_text()
functions = []
for name in ('enable', 'disable', 'work', 'close', 'play_effect'):
    function = re.search(r'^static (?:int|void) spmi_haptics_' + name + r'\(.*?^}', source, re.M | re.S)
    if not function:
        raise SystemExit(f'missing driver function {name}')
    functions.append(function.group())

fixture = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#define HAP_VMAX_MIN_MV 116
#define HAP_VMAX_MAX_MV 3596
#define HAP_PLAY 1
#define HAP_STOP 0
#define SC_MAX_COUNT 5
#define dev_err(...) ((void)0)
#define container_of(ptr, type, field) ((type *)((char *)(ptr) - offsetof(type, field)))
#define atomic_set(ptr, val) (*(ptr) = (val))
#define atomic_read(ptr) (*(ptr))
struct work_struct { bool pending; };
struct spmi_haptics { struct work_struct work; int magnitude, vmax, sc_count, play_lock; };
struct input_dev { struct spmi_haptics *state; };
struct ff_effect { struct { struct { unsigned short strong_magnitude, weak_magnitude; } rumble; } u; };
#define input_get_drvdata(dev) ((dev)->state)
static bool callback, running, enabled, fail_voltage, fail_play;
static int voltage_writes;
static void mutex_lock(int *held) { assert(!callback && !*held); *held = 1; }
static void mutex_unlock(int *held) { assert(*held); *held = 0; }
static void schedule_work(struct work_struct *w) { w->pending = true; }
static void cancel_work_sync(struct work_struct *w) { w->pending = false; }
static int spmi_haptics_write_vmax(struct spmi_haptics *h) {
    assert(!callback && h->play_lock); voltage_writes++; return fail_voltage ? -1 : 0;
}
static int spmi_haptics_set_auto_res(struct spmi_haptics *h, bool on) {
    assert(!callback && h->play_lock); return 0;
}
static int spmi_haptics_module_enable(struct spmi_haptics *h, bool on) {
    assert(!callback && h->play_lock); enabled = on; return 0;
}
static int spmi_haptics_write_play_control(struct spmi_haptics *h, int on) {
    assert(!callback && h->play_lock);
    if (on && fail_play) return -1;
    running = on; return 0;
}
'''
cases = r'''
static struct spmi_haptics h;
static struct input_dev dev = { &h };
static void request(unsigned strong, unsigned weak) {
    struct ff_effect e = { .u.rumble = { strong, weak } };
    callback = true;
    assert(!spmi_haptics_play_effect(&dev, NULL, &e));
    callback = false;
    assert(h.work.pending);
}
static void drain(void) {
    assert(h.work.pending);
    h.work.pending = false;
    spmi_haptics_work(&h.work);
    assert(!h.play_lock);
}
int main(void) {
    request(0xffff, 0); request(0, 0); drain();
    assert(!running && !enabled && !voltage_writes);
    request(50 << 8, 0xffff); drain();
    assert(enabled && running && h.vmax == 1856);
    request(0, 0); spmi_haptics_close(&dev);
    assert(!enabled && !running && !h.work.pending);
    request(0, 25 << 10); drain();
    assert(enabled && running && h.vmax == 986);
    fail_voltage = true; request(0xffff, 0); drain();
    assert(!enabled && !running);
    fail_voltage = false; fail_play = true; request(0xffff, 0); drain();
    assert(!enabled && !running);
    fail_play = false; h.sc_count = SC_MAX_COUNT + 1;
    request(0xffff, 0); drain();
    assert(!enabled && !running && voltage_writes == 4);
    puts("PASS deferred haptics, coalesced stop, close, weak fallback, failed writes and short circuit");
}
'''
with tempfile.TemporaryDirectory() as tmp:
    binary = Path(tmp) / 'haptics'
    subprocess.run([os.environ.get('CC', 'cc'), '-x', 'c', '-std=c11', '-Wall', '-Werror',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all', '-', '-o', binary],
                   input='\n'.join([fixture, *functions, cases]), text=True, check=True)
    subprocess.run([binary], check=True)
