// Synthetic init and HAL. No vendor code or real crashes are needed.
#include "child-errors.h"

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>

using tulip::FirstLaunch;
using Hal = FirstLaunch::Hal;
using tulip::Site;

static siginfo_t Reap(pid_t child, int code = CLD_KILLED, int status = SIGABRT) {
    siginfo_t info{};
    info.si_pid = child;
    info.si_code = code;
    info.si_status = status;
    return info;
}

// Model the original failure branch with an exit sentinel instead of crashing.
static int Constructor(int fd, bool fallback_ok) {
    if (fallback_ok) return 0;
    errno = EIO;
    tulip::Report(fd, Site::BothLoadsFailed);
    assert(errno == EIO);
    return 6;
}

static void CheckExec(const char* path, bool fallback_ok) {
    FirstLaunch launch(Hal::Keymaster);
    int fd = launch.Prepare();
    assert(fd > STDERR_FILENO);
    char number[32];
    snprintf(number, sizeof(number), "%d", fd);
    pid_t pid = fork();
    assert(pid >= 0);
    if (pid == 0) {
        if (!tulip::PassToExec(fd)) _exit(99);
        execl(path, path, "--fixture", number, fallback_ok ? "ok" : "failed", nullptr);
        _exit(100);
    }
    launch.Bind(pid);
    assert(fcntl(fd, F_GETFD) == FD_CLOEXEC);
    siginfo_t info{};
    assert(waitid(P_PID, pid, &info, WEXITED) == 0);
    assert(info.si_code == CLD_EXITED && info.si_status == (fallback_ok ? 0 : 6));
    // Inject a synthetic abort after the child has exited to exercise the gate.
    assert(!launch.Finish(Reap(pid + 1)).site);
    const auto marker = launch.Finish(Reap(pid));
    if (fallback_ok) {
        assert(!marker.hal && !marker.site);
    } else {
        assert(marker.hal && !strcmp(marker.hal, "keymaster"));
        assert(marker.site && !strcmp(marker.site, "both_loads_failed"));
    }
    assert(!launch.Finish(Reap(pid)).site);
    assert(launch.Prepare() == -1);
    assert(fcntl(fd, F_GETFD) == -1 && errno == EBADF);
}

static void CheckSites() {
    const char* labels[] = {"both_loads_failed", "null_shared_buffer", "get_version_command",
                            "get_version_status", "set_version_command", "set_version_status"};
    for (unsigned i = 0; i < 6; ++i) {
        FirstLaunch gate(Hal::Gatekeeper);
        int fd = gate.Prepare();
        gate.Bind(81);
        tulip::Report(tulip::Adopt(fd), static_cast<Site>(256 + i));
        errno = EBUSY;
        const auto marker = gate.Finish(Reap(81, CLD_DUMPED));
        assert(errno == EBUSY);
        assert(marker.hal && !strcmp(marker.hal, "gatekeeper"));
        assert(marker.site && !strcmp(marker.site, labels[i]));
    }
}

static void CheckIsolation() {
    FirstLaunch km(Hal::Keymaster), gk(Hal::Gatekeeper);
    int a = km.Prepare(), b = gk.Prepare();
    assert(a != b);
    km.Bind(70);
    gk.Bind(81);
    tulip::Report(a, Site::GetVersionStatus);
    tulip::Report(b, Site::NullSharedBuffer);
    assert(!km.Finish(Reap(81)).site);
    assert(!strcmp(gk.Finish(Reap(81)).site, "null_shared_buffer"));
    assert(!strcmp(km.Finish(Reap(70)).site, "get_version_status"));
}

static void CheckRejections() {
    for (int i = 0; i < 8; ++i) {
        FirstLaunch launch(Hal::Keymaster);
        int fd = launch.Prepare();
        launch.Bind(70);
        auto info = Reap(70);
        switch (i) {
            case 0: info = Reap(70, CLD_EXITED, 6); break;
            case 1: info = Reap(70, CLD_KILLED, SIGTERM); break;
            case 2: tulip::Report(fd, Site::GetVersionCommand); break;
            case 3: assert(eventfd_write(fd, UINT64_MAX - 1) == 0); break;
            case 4: assert(eventfd_write(fd, 42) == 0); break;
            case 5: assert(fcntl(fd, F_SETFL, 0) == 0); assert(tulip::Adopt(fd) == -1); break;
            case 6: tulip::Report(fd, static_cast<Site>(999)); break;
            case 7: break;
        }
        if (i < 4) assert(Constructor(fd, false) == 6);
        assert(!launch.Finish(info).site);
        assert(launch.Prepare() == -1);
    }
    FirstLaunch failed(Hal::Keymaster);
    assert(failed.Prepare() >= 0);
    failed.Bind(-1);
    assert(failed.Prepare() == -1);
    assert(Constructor(-1, false) == 6);
}

int main(int argc, char** argv) {
    if (!tulip::kEnabled) {
        FirstLaunch disabled(Hal::Keymaster);
        assert(disabled.Prepare() == -1);
        int fd = eventfd(0, EFD_CLOEXEC | EFD_NONBLOCK);
        assert(fd > STDERR_FILENO);
        assert(!tulip::PassToExec(fd) && tulip::Adopt(fd) == -1);
        assert(Constructor(fd, false) == 6);
        eventfd_t value;
        assert(eventfd_read(fd, &value) == -1 && errno == EAGAIN);
        close(fd);
        puts("PASS disabled by default");
        return 0;
    }
    if (argc == 4 && !strcmp(argv[1], "--fixture")) {
        const int fd = tulip::Adopt(atoi(argv[2]));
        assert(fd >= 0 && fcntl(fd, F_GETFD) == FD_CLOEXEC);
        return Constructor(fd, !strcmp(argv[3], "ok"));
    }
    CheckExec(argv[0], false);
    CheckExec(argv[0], true);
    CheckSites();
    CheckIsolation();
    CheckRejections();
    puts("PASS exec handoff, fallback, six sites, HAL isolation, rejection and retry checks");
}
