// SPDX-License-Identifier: GPL-2.0-only
/* Only linked into the disposable QEMU init, never the Tulip ramdisk. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/utsname.h>
#include <unistd.h>

bool test_early_modules(void)
{
	struct utsname uts;
	char name[128];
	int count = 0;

	if (uname(&uts) || chdir("/lib/modules") || chdir(uts.release))
		return false;
	FILE *list = fopen("modules.load", "r");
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
	printf("Inserted %d early modules on %s\n", count, uts.release);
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

bool test_io_controller(void)
{
	if (mkdir("/dev/blkio", 0755) || mount("cgroup", "/dev/blkio", "cgroup", 0, "blkio"))
		return false;
	bool ok = !mkdir("/dev/blkio/background", 0755) &&
		  !access("/dev/blkio/background/blkio.bfq.weight", W_OK) &&
		  !access("/dev/blkio/background/blkio.prio.class", W_OK) &&
		  !rmdir("/dev/blkio/background");
	return !umount("/dev/blkio") && ok;
}
