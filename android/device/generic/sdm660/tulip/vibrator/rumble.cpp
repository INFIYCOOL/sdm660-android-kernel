#include "rumble.h"

#include <dirent.h>
#include <fcntl.h>
#include <linux/input.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

namespace tulip {
// Event numbers change with probe order. Never send effects to a gamepad.
static int openMotor() {
    DIR* devices = opendir("/dev/input");
    if (!devices) return -1;
    int motor = -1;
    while (auto* entry = readdir(devices)) {
        const char* name = entry->d_name;
        if (strncmp(name, "event", 5) || !name[5] || name[5 + strspn(name + 5, "0123456789")])
            continue;
        int candidate = openat(dirfd(devices), name, O_CLOEXEC | O_WRONLY | O_NOFOLLOW | O_NONBLOCK);
        if (candidate < 0) continue;
        char inputName[64] = {};
        uint8_t bits[(FF_CNT + 7) / 8] = {};
        if (ioctl(candidate, EVIOCGNAME(sizeof(inputName)), inputName) == sizeof("spmi_haptics") &&
            !memcmp(inputName, "spmi_haptics", sizeof("spmi_haptics")) &&
            ioctl(candidate, EVIOCGBIT(EV_FF, sizeof(bits)), bits) > FF_RUMBLE / 8 &&
            (bits[FF_RUMBLE / 8] & (1U << (FF_RUMBLE % 8)))) {
            motor = candidate;
            break;
        }
        close(candidate);
    }
    closedir(devices);
    return motor;
}

bool Rumble::play(int value) {
    input_event event{};
    event.type = EV_FF;
    event.code = id;
    event.value = value;
    return write(fd, &event, sizeof(event)) == sizeof(event);
}

bool Rumble::start(uint32_t milliseconds) {
    // Zero is an indefinite effect in ff-memless. Linux documents a 32767 ms limit.
    if (!milliseconds || milliseconds > 0x7fff || !stop()) return false;
    fd = openMotor();
    if (fd < 0) return false;
    ff_effect effect{};
    effect.type = FF_RUMBLE;
    effect.id = -1;
    effect.replay.length = milliseconds;
    // The pinned PMIC driver interprets the high byte as a percentage.
    effect.u.rumble.strong_magnitude = 50 << 8;
    if (ioctl(fd, EVIOCSFF, &effect) < 0 || effect.id < 0) {
        close(fd);
        fd = -1;
        return false;
    }
    id = effect.id;
    if (play(1)) return true;
    stop();
    return false;
}

bool Rumble::stop() {
    if (fd < 0) return true;
    bool stopped = play(0);
    bool erased = ioctl(fd, EVIOCRMFF, id) == 0;
    close(fd);
    fd = id = -1;
    return stopped && erased;
}
}  // namespace tulip
