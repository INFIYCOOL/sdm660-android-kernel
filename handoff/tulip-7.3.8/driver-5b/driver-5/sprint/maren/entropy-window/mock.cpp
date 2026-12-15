// Host-only stand-ins for AOSP logging, clock and the module loader.
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <iostream>
#include <string>
#include <unistd.h>

namespace android::base {
using boot_clock = std::chrono::steady_clock;
}
struct Line {
    ~Line() { std::cout << '\n'; }
    template <class T> Line& operator<<(T value) { std::cout << value; return *this; }
};
#define LOG(level) Line() << #level " "

static int phase, roots, reads;
static std::string mode;
static const char* fixture;
extern "C" int __real_open(const char*, int, ...);
extern "C" int __real_openat(int, const char*, int, ...);
extern "C" int __wrap_open(const char* path, int flags, ...) {
    assert(phase == 1 && !strcmp(path, "/sys"));
    assert(flags == (O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW));
    ++roots;
    return __real_open(fixture, flags);
}
extern "C" int __wrap_openat(int fd, const char* path, int flags, ...) {
    assert(phase == 1 && (flags & O_ACCMODE) == O_RDONLY);
    assert(!(flags & (O_CREAT | O_TRUNC | O_APPEND)));
    assert(path[0] != '/' && !strstr(path, ".."));
    if (strncmp(path, "block/", 6) && strncmp(path, "module/", 7)) {
        assert(!strcmp(path, "class/misc/hw_random/rng_available") ||
               !strcmp(path, "class/misc/hw_random/rng_current") ||
               !strcmp(path, "bus/platform/devices"));
        ++reads;
        if (mode == "denied") { errno = EACCES; return -1; }
    }
    return __real_openat(fd, path, flags);
}

enum class BootMode { NORMAL_MODE, CHARGER_MODE, RECOVERY_MODE };
struct FirstStageConsoleParam { static constexpr int DISABLED = 0; };
static const char* kEnvInitModuleDurationMs = "TEST_DURATION";
static BootMode GetBootMode(int, int) {
    if (mode == "recovery") return BootMode::RECOVERY_MODE;
    if (mode == "charger") return BootMode::CHARGER_MODE;
    return BootMode::NORMAL_MODE;
}
static bool LoadKernelModules(BootMode, int, bool, int& count) {
    assert(phase == 0);
    phase = 1;
    count = mode == "empty" ? 0 : 17;
    return mode != "failed" && mode != "fatal";
}
static void MaybeResumeFromHibernation(int) {
    assert(phase == 1);
    phase = 2;
}

// Replaced with the actual patched include and module block by test-window.py.
// INSERT_INCLUDE
int main(int argc, char** argv) {
    assert(argc == 4);
    fixture = argv[1];
    mode = argv[2];
    const int cmdline = 0, bootconfig = 0;
    const int want_console = mode == "failed";
    const bool want_parallel = mode == "parallel";
    // INSERT_MODULE_BLOCK
    assert(phase == 2);
    assert(roots == (atoi(argv[3]) >= 0));
    assert(reads == atoi(argv[3]) || (!reads && atoi(argv[3]) == -1));
}
