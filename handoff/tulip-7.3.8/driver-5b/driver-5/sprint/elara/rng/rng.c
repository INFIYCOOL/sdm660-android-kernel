/* One read-only snapshot. The caller supplies a trusted sysfs-shaped root. */
#define _POSIX_C_SOURCE 200809L
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define HWRNG "class/misc/hw_random/"
#define DEVICES "bus/platform/devices"
#define PREFIX "smccc_trng"
#define SPACE " \t\r\n\v\f"
enum { CAP = 4096 };

static const char *failure(int err)
{
    if (err == ENOENT || err == ENOTDIR) return "missing";
    if (err == EACCES || err == EPERM) return "denied";
    return "error";
}

/* Reject a full buffer so a partial provider name cannot match. */
static const char *attribute(int root, const char *path, char *buf)
{
    int fd = openat(root, path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) return failure(errno);
    struct stat st;
    if (fstat(fd, &st) < 0 || !S_ISREG(st.st_mode)) {
        close(fd);
        return "error";
    }
    size_t used = 0;
    while (used < CAP) {
        ssize_t n = read(fd, buf + used, CAP - used);
        if (n < 0 && errno == EINTR) continue;
        if (n < 0) {
            const char *status = failure(errno);
            close(fd);
            return status;
        }
        if (!n) break;
        used += (size_t)n;
    }
    close(fd);
    if (used == CAP || memchr(buf, '\0', used)) return "error";
    buf[used] = '\0';
    return NULL;
}

static void providers(int root, const char **available, const char **current)
{
    char list[CAP], value[CAP];
    *available = attribute(root, HWRNG "rng_available", list);
    *current = attribute(root, HWRNG "rng_current", value);
    char *name = NULL;
    if (!*current) {
        name = strtok(value, SPACE);
        if (!name) *current = "empty";
        else if (strtok(NULL, SPACE)) *current = "inconsistent";
        else if (!strcmp(name, "none")) *current = "none";
    }
    if (!*available) {
        int listed = 0, none = 0, match = 0;
        for (char *p = strtok(list, SPACE); p; p = strtok(NULL, SPACE)) {
            if (!strcmp(p, "none")) none = 1;
            else listed = 1;
            if (name && !strcmp(p, name)) match = 1;
        }
        *available = !listed ? "none" : none ? "inconsistent" : "listed";
        if (!*current && (!match || none)) *current = "inconsistent";
    }
    if (!*current) *current = "selected";
}

static const char *binding(int bus, const char *device)
{
    struct stat st;
    char path[512];
    int n = snprintf(path, sizeof(path), "%s/driver", device);
    if (n < 0 || (size_t)n >= sizeof(path)) return "error";
    if (fstatat(bus, path, &st, AT_SYMLINK_NOFOLLOW) < 0) {
        if (errno != ENOENT) return failure(errno);
        /* A disappearing device is insufficient evidence for unbound. */
        if (fstatat(bus, device, &st, 0) < 0)
            return errno == ENOENT ? "inconsistent" : failure(errno);
        return S_ISDIR(st.st_mode) ? "unbound" : "inconsistent";
    }
    if (!S_ISLNK(st.st_mode)) return "inconsistent";
    if (fstatat(bus, path, &st, 0) < 0)
        return errno == ENOENT ? "inconsistent" : failure(errno);
    return S_ISDIR(st.st_mode) ? "bound" : "inconsistent";
}

static void platform(int root, const char **presence, const char **driver)
{
    int fd = openat(root, DEVICES, O_RDONLY | O_DIRECTORY);
    DIR *dir = fd < 0 ? NULL : fdopendir(fd);
    if (!dir) {
        *presence = failure(errno);
        if (fd >= 0) close(fd);
        return;
    }
    const char *result = NULL;
    for (;;) {
        errno = 0;
        struct dirent *entry = readdir(dir);
        if (!entry) {
            if (errno) *presence = failure(errno);
            else {
                *presence = result ? "present" : "absent";
                *driver = result ? result : "none";
            }
            break;
        }
        if (strncmp(entry->d_name, PREFIX, sizeof(PREFIX) - 1)) continue;
        const char *state = binding(fd, entry->d_name);
        if (!result) result = state;
        else if (strcmp(result, state)) result = "mixed";
    }
    closedir(dir);
}

int main(int argc, char **argv)
{
    if (argc != 2 || !argv[1][0]) return 2;
    const char *available, *current, *presence, *driver = "unknown";
    int root = open(argv[1], O_RDONLY | O_DIRECTORY);
    if (root < 0) available = current = presence = failure(errno);
    else {
        providers(root, &available, &current);
        platform(root, &presence, &driver);
        close(root);
    }
    if (printf("availability=%s selection=%s smccc_platform=%s smccc_binding=%s\n",
               available, current, presence, driver) < 0) return 1;
    return fflush(stdout) != 0;
}
