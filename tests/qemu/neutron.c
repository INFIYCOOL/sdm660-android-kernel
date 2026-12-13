// SPDX-License-Identifier: GPL-2.0-only
/* Only linked into the disposable QEMU init, never the Tulip ramdisk. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdio.h>
#include <dirent.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/utsname.h>
#include <unistd.h>

bool test_tulip_sensors(void)
{
	const char *modules[] = {
		"qcom_smgr", "qcom_smgr_accel", "qcom_smgr_gyro",
		"qcom_smgr_mag", "qcom_smgr_pressure", "qcom_smgr_prox",
	};
	char path[160];

	if (access("/sys/bus/iio", F_OK))
		return false;
	for (size_t i = 0; i < sizeof(modules) / sizeof(*modules); i++) {
		const char *prefix = i ? "platform:" : "qrtr:";
		snprintf(path, sizeof(path), "/sys/module/%s/drivers", modules[i]);
		DIR *dir = opendir(path);
		bool found = false;
		if (dir) {
			struct dirent *entry;
			while ((entry = readdir(dir))) {
				if (strncmp(entry->d_name, prefix, strlen(prefix)) == 0 &&
				    !faccessat(dirfd(dir), entry->d_name, F_OK, 0))
					found = true;
			}
			closedir(dir);
		}
		if (!found) {
			fprintf(stderr, "No %s driver registered for %s\n", prefix, modules[i]);
			return false;
		}
	}
	return true;
}

bool test_modules(const char *stage, const char *path)
{
	struct utsname uts;
	char name[128];
	int count = 0;

	if (uname(&uts) || chdir("/lib/modules") || chdir(uts.release))
		return false;
	FILE *list = fopen(path, "r");
	if (!list)
		return false;
	while (fgets(name, sizeof(name), list)) {
		name[strcspn(name, "\n")] = 0;
		int fd = open(name, O_RDONLY);
		if (fd < 0 || syscall(SYS_finit_module, fd, "", 0)) {
			printf("Module %s failed (errno %d)\n", name, errno);
			if (fd >= 0)
				close(fd);
			break;
		}
		close(fd);
		count++;
	}
	bool complete = feof(list) && !ferror(list);
	fclose(list);
	printf("Inserted %d %s modules on %s\n", count, stage, uts.release);
	return !chdir("/") && complete && count > 0;
}

#define GADGET "/config/usb_gadget/"
#define ANDROID "/sys/class/android_usb/"

static bool disconnected(const char *path)
{
	char state[32];
	int fd = open(path, O_RDONLY);
	if (fd < 0)
		return false;
	ssize_t len = read(fd, state, sizeof(state));
	close(fd);
	return len == sizeof("DISCONNECTED\n") - 1 && !memcmp(state, "DISCONNECTED\n", len);
}

bool test_usb_class(void)
{
	if (mkdir("/config", 0755) || mount("configfs", "/config", "configfs", 0, NULL))
		return false;
	bool ok = !mkdir(GADGET "a", 0755) && !mkdir(GADGET "b", 0755) &&
		  disconnected(ANDROID "android0/state") && disconnected(ANDROID "android1/state") &&
		  !rmdir(GADGET "a") && access(ANDROID "android0/state", F_OK) && errno == ENOENT &&
		  disconnected(ANDROID "android1/state") && !mkdir(GADGET "c", 0755) &&
		  disconnected(ANDROID "android0/state") && !rmdir(GADGET "b") &&
		  !rmdir(GADGET "c");
	return !umount("/config") && ok;
}

static bool write_setting(const char *path, const char *value)
{
	int fd = open(path, O_WRONLY);
	if (fd < 0)
		return false;
	ssize_t n = write(fd, value, strlen(value));
	close(fd);
	return n == (ssize_t)strlen(value);
}

bool test_io_controller(void)
{
	if (mkdir("/dev/blkio", 0755) || mount("cgroup", "/dev/blkio", "cgroup", 0, "blkio"))
		return false;
	bool ok = !mkdir("/dev/blkio/background", 0755) &&
		  write_setting("/dev/blkio/background/blkio.bfq.weight", "10") &&
		  write_setting("/dev/blkio/background/blkio.prio.class", "restrict-to-be") &&
		  !rmdir("/dev/blkio/background");
	return !umount("/dev/blkio") && ok;
}

bool test_synthetic_events(void)
{
	if (mkdir("/trace", 0700) || mount("tracefs", "/trace", "tracefs", 0, NULL))
		return false;
	bool ok = write_setting("/trace/synthetic_events", "tulip_probe u64 duration;\n") &&
		  !access("/trace/events/synthetic/tulip_probe/format", R_OK) &&
		  write_setting("/trace/synthetic_events", "!tulip_probe\n");
	return !umount("/trace") && ok;
}
