// Host test. All device operations are wrapped at link time.
#include "transmitter.h"
#include <cassert>
#include <cerrno>
#include <cstdarg>
#include <cstring>
#include <fcntl.h>
#include <sys/ioctl.h>
#include <linux/lirc.h>
#include <time.h>
#include <unistd.h>

static int opens, closes, writes, sleeps, lastHz, fault;
static std::vector<int32_t> pulses;
static long gapUs;

extern "C" int __wrap_open(const char* path, int flags, ...) {
    assert(!strcmp(path, "/dev/lirc0"));
    assert(flags == (O_WRONLY | O_CLOEXEC | O_NOFOLLOW));
    if (fault == ENOENT) {
        errno = ENOENT;
        return -1;
    }
    ++opens;
    return 42;
}
extern "C" int __wrap_close(int fd) {
    assert(fd == 42);
    ++closes;
    return 0;
}
extern "C" int __wrap_ioctl(int fd, unsigned long op, ...) {
    assert(fd == 42);
    va_list args;
    va_start(args, op);
    auto data = va_arg(args, uint32_t*);
    va_end(args);
    if (op == LIRC_GET_FEATURES) {
        *data = LIRC_CAN_SEND_PULSE;
        if (fault != EOPNOTSUPP) *data |= LIRC_CAN_SET_SEND_CARRIER;
    } else {
        assert(op == LIRC_SET_SEND_CARRIER);
        if (fault == EPERM) {
            errno = EPERM;
            return -1;
        }
        lastHz = *data;
    }
    return 0;
}
extern "C" ssize_t __wrap_write(int fd, const void* buf, size_t bytes) {
    assert(fd == 42);
    ++writes;
    auto start = static_cast<const int32_t*>(buf);
    pulses.assign(start, start + bytes / sizeof(int32_t));
    assert(pulses.size() % 2);
    return fault == EIO ? bytes - 1 : bytes;
}
extern "C" int __wrap_nanosleep(const timespec* req, timespec* left) {
    ++sleeps;
    assert(opens == closes);
    if (fault == EINTR) {
        *left = {0, 123000};
        fault = 0;
        errno = EINTR;
        return -1;
    }
    gapUs = req->tv_sec * 1000000 + req->tv_nsec / 1000;
    return 0;
}

int main() {
    using tulip::sendIr;
    assert(sendIr(-1, {1000}) == EOPNOTSUPP);
    assert(sendIr(60001, {1000}) == EOPNOTSUPP);
    assert(sendIr(38000, {}) == EINVAL);
    assert(sendIr(38000, {1, 0}) == EINVAL);
    assert(sendIr(38000, {-5}) == EINVAL);
    assert(sendIr(38000, {100001}) == EINVAL);
    assert(sendIr(38000, {1000, 1999001}) == EINVAL);
    assert(sendIr(38000, std::vector<int32_t>(1025, INT32_MAX)) == EINVAL);
    assert(opens == 0);
    for (int hz : {30000, 60000}) {
        assert(sendIr(hz, std::vector<int32_t>(16, 1000)) == 0);
        assert(lastHz == hz && pulses.size() == 15 && gapUs == 1000);
    }
    assert(sendIr(38000, {9000, 4500, 560}) == 0);
    assert(pulses == std::vector<int32_t>({9000, 4500, 560}) && sleeps == 2);
    for (int error : {ENOENT, EOPNOTSUPP, EPERM, EIO}) {
        fault = error;
        assert(sendIr(38000, {1000, 1000}) == error);
    }
    assert(writes == 4 && sleeps == 2);
    fault = EINTR;
    assert(sendIr(38000, {1000, 1000}) == 0);
    assert(sleeps == 4 && gapUs == 123 && opens == closes);
}
