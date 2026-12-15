// Host fixture. All input device and directory operations are simulated.
#include "rumble.h"
#include <cassert>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <dirent.h>
#include <fcntl.h>
#include <initializer_list>
#include <linux/input.h>
#include <sys/ioctl.h>
#include <unistd.h>

static dirent entry;
static int cursor, openCount, active, uploads, erases;
static unsigned duration;
enum Failure { None, Missing, NoRumble, Upload, Play, Erase };
static Failure fail;

extern "C" DIR* __wrap_opendir(const char* path) {
    assert(!strcmp(path, "/dev/input"));
    cursor = 0;
    return fail == Missing ? nullptr : reinterpret_cast<DIR*>(&entry);
}
extern "C" dirent* __wrap_readdir(DIR*) {
    const char* names[] = {".", "event", "event0", "event1extra", "event17", nullptr};
    if (!names[cursor]) return nullptr;
    strcpy(entry.d_name, names[cursor++]);
    return &entry;
}
extern "C" int __wrap_dirfd(DIR*) { return 41; }
extern "C" int __wrap_closedir(DIR*) { return 0; }
extern "C" int __wrap_openat(int dir, const char* name, int flags, ...) {
    assert(dir == 41 && !openCount && flags == (O_WRONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK));
    ++openCount;
    if (!strcmp(name, "event0")) return 42;
    assert(!strcmp(name, "event17"));
    return 43;
}
extern "C" int __wrap_close(int fd) {
    assert((fd == 42 || fd == 43) && openCount == 1);
    --openCount;
    return 0;
}
extern "C" int __wrap_ioctl(int fd, unsigned long op, ...) {
    va_list args;
    va_start(args, op);
    int result = 0;
    if (op == EVIOCGNAME(64)) {
        auto name = va_arg(args, char*);
        strcpy(name, fd == 42 ? "gamepad" : "spmi_haptics");
        result = strlen(name) + 1;
    } else {
        assert(fd == 43 && openCount == 1);
        if (op == EVIOCGBIT(EV_FF, (FF_CNT + 7) / 8)) {
            auto bits = va_arg(args, uint8_t*);
            if (fail != NoRumble) bits[FF_RUMBLE / 8] |= 1U << (FF_RUMBLE % 8);
            result = (FF_CNT + 7) / 8;
        } else if (op == EVIOCSFF) {
            auto effect = va_arg(args, ff_effect*);
            assert(effect->type == FF_RUMBLE && effect->id == -1 && !active);
            assert(effect->replay.length && effect->u.rumble.strong_magnitude);
            duration = effect->replay.length;
            if (fail == Upload) result = -1;
            else { effect->id = 7; ++uploads; }
        } else {
            assert(op == EVIOCRMFF && va_arg(args, int) == 7 && !active);
            ++erases;
            if (fail == Erase) result = -1;
        }
    }
    va_end(args);
    return result;
}
extern "C" ssize_t __wrap_write(int fd, const void* buf, size_t size) {
    assert(fd == 43 && size == sizeof(input_event));
    auto event = static_cast<const input_event*>(buf);
    assert(event->type == EV_FF && event->code == 7);
    if (fail == Play && event->value) return size - 1;
    active = event->value;
    return size;
}
int main() {
    {
        tulip::Rumble rumble;
        assert(!rumble.start(0) && !rumble.start(32768) && !rumble.start(UINT32_MAX));
        assert(!uploads && rumble.stop());
        for (Failure fault : {Missing, NoRumble, Upload, Play}) {
            fail = fault;
            assert(!rumble.start(2000) && !active && !openCount && uploads == erases);
        }
        fail = None;
        assert(rumble.start(2000) && active == 1 && duration == 2000);
        assert(rumble.start(32767) && active == 1 && duration == 32767);
        fail = Erase;
        assert(!rumble.stop() && !active && !openCount);
        fail = None;
        assert(rumble.start(1) && active && duration == 1);
    }
    assert(!active && !openCount && uploads == erases);
    puts("PASS Tulip vibrator selection, timed effects, cancellation, cleanup and I/O errors");
}
