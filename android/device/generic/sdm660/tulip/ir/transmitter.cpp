#include "transmitter.h"

#include <cerrno>
#include <fcntl.h>
#include <sys/ioctl.h>
#include <linux/lirc.h>
#include <time.h>
#include <unistd.h>

namespace tulip {
namespace {
int sendPulses(int fd, uint32_t hz, const int32_t* data, size_t bytes) {
    uint32_t flags = 0;
    if (ioctl(fd, LIRC_GET_FEATURES, &flags) < 0) return errno;
    constexpr uint32_t needed = LIRC_CAN_SEND_PULSE | LIRC_CAN_SET_SEND_CARRIER;
    if ((flags & needed) != needed) return EOPNOTSUPP;
    if (ioctl(fd, LIRC_SET_SEND_CARRIER, &hz) < 0) return errno;
    // A single write is a whole transmission. Retrying a partial write
    // could send the wrong command.
    ssize_t n = write(fd, data, bytes);
    if (n < 0) return errno;
    return static_cast<size_t>(n) == bytes ? 0 : EIO;
}
}

int sendIr(int32_t hz, const std::vector<int32_t>& pattern) {
    if (hz < kMinHz || hz > kMaxHz) return EOPNOTSUPP;
    if (pattern.empty() || pattern.size() > 1024) return EINVAL;

    // LIRC requires an odd number of durations ending in a pulse. Android
    // also accepts a final silent interval. Wait for it in userspace.
    const size_t count = (pattern.size() - 1) | size_t{1};
    const int32_t tail = count == pattern.size() ? 0 : pattern.back();
    int64_t total = 0;
    for (int32_t us : pattern) {
        if (us <= 0) return EINVAL;
        total += us;
    }
    // gpio-ir-tx masks local interrupts for the duration of each write.
    // Limit this bring-up implementation to short remote-control frames.
    if (total > 2000000 || total - tail > 100000) return EINVAL;

    int fd = open("/dev/lirc0", O_WRONLY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) return errno;
    int error = sendPulses(fd, static_cast<uint32_t>(hz), pattern.data(),
                           count * sizeof(pattern[0]));
    close(fd);
    if (error || !tail) return error;
    timespec wait{tail / 1000000, (tail % 1000000) * 1000L};
    while (nanosleep(&wait, &wait) < 0) {
        if (errno != EINTR) return errno;
    }
    return 0;
}
}
