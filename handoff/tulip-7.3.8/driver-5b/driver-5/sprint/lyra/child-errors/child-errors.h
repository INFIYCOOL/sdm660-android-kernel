// Linux host prototype for a matched diagnostic init and two instrumented HALs.
#pragma once

#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <sys/eventfd.h>
#include <sys/wait.h>
#include <unistd.h>

namespace tulip {

// The values are terminal assertion sites. No strings or arguments cross the fd.
enum class Site : uint64_t {
    BothLoadsFailed = 256,
    NullSharedBuffer,
    GetVersionCommand,
    GetVersionStatus,
    SetVersionCommand,
    SetVersionStatus,
};

inline const char* Label(Site site) {
    switch (site) {
        case Site::BothLoadsFailed: return "both_loads_failed";
        case Site::NullSharedBuffer: return "null_shared_buffer";
        case Site::GetVersionCommand: return "get_version_command";
        case Site::GetVersionStatus: return "get_version_status";
        case Site::SetVersionCommand: return "set_version_command";
        case Site::SetVersionStatus: return "set_version_status";
    }
    return nullptr;
}

struct Marker {
    const char* hal;
    const char* site;
};

struct KeepErrno {
    int saved = errno;
    ~KeepErrno() { errno = saved; }
};

#if defined(TULIP_CHILD_ERRORS) && TULIP_CHILD_ERRORS == 1
inline constexpr bool kEnabled = true;
#else
inline constexpr bool kEnabled = false;
#endif

// Called in the fork child only, immediately before exec. Parent keeps CLOEXEC.
inline bool PassToExec(int fd) {
    KeepErrno guard;
    return kEnabled && fd > STDERR_FILENO && fcntl(fd, F_SETFD, 0) == 0;
}

// Use only the private fd supplied by the matching launcher. Re-seal it before
// running the instrumented constructor. No lookup by path or environment.
inline int Adopt(int fd) {
    KeepErrno guard;
    if (!kEnabled || fd <= STDERR_FILENO) return -1;
    if (fcntl(fd, F_SETFD, FD_CLOEXEC) != 0) return -1;
    const int flags = fcntl(fd, F_GETFL);
    return flags >= 0 && (flags & O_NONBLOCK) ? fd : -1;
}

// Immediately before the original fatal assertion. Never replace the assertion.
inline void Report(int adopted_fd, Site site) {
    KeepErrno guard;
    if (!kEnabled || adopted_fd <= STDERR_FILENO || !Label(site)) return;
    const uint64_t code = static_cast<uint64_t>(site);
    const ssize_t written = write(adopted_fd, &code, sizeof(code));
    (void)written;  // Best effort only. A full or unavailable channel loses evidence.
}

// One instance per eligible service, kept by init across all restart attempts.
class FirstLaunch {
  public:
    enum class Hal { Keymaster, Gatekeeper };
    explicit FirstLaunch(Hal hal) : hal_(hal) {}
    FirstLaunch(const FirstLaunch&) = delete;
    FirstLaunch& operator=(const FirstLaunch&) = delete;
    ~FirstLaunch() { Close(); }

    int Prepare() {
        KeepErrno guard;
        if (!kEnabled || attempted_) return -1;
        attempted_ = true;
        fd_ = eventfd(0, EFD_CLOEXEC | EFD_NONBLOCK);
        if (fd_ <= STDERR_FILENO) Close();
        return fd_;
    }

    void Bind(pid_t child) {
        if (fd_ < 0 || pid_ != -1) return;
        if (child <= 1) Close();
        else pid_ = child;
    }

    // Call on the matching reaped child before any restart. The real wait status
    // belongs to init. This function neither waits for a process nor reaps one.
    Marker Finish(const siginfo_t& info) {
        KeepErrno guard;
        if (fd_ < 0 || pid_ <= 1 || info.si_pid != pid_) return {};
        uint64_t code = 0;
        const bool aborted = (info.si_code == CLD_KILLED || info.si_code == CLD_DUMPED) &&
                             info.si_status == SIGABRT;
        const int flags = fcntl(fd_, F_GETFL);
        const bool received = aborted && flags >= 0 && (flags & O_NONBLOCK) &&
                              read(fd_, &code, sizeof(code)) == sizeof(code);
        Close();
        // eventfd adds writes. Any two valid codes sum outside the allowed range.
        const char* site = received ? Label(static_cast<Site>(code)) : nullptr;
        if (!site) return {};
        return {hal_ == Hal::Keymaster ? "keymaster" : "gatekeeper", site};
    }

  private:
    void Close() {
        KeepErrno guard;
        if (fd_ >= 0) close(fd_);
        fd_ = -1;
    }

    const Hal hal_;
    bool attempted_ = false;
    int fd_ = -1;
    pid_t pid_ = -1;
};

}  // namespace tulip
