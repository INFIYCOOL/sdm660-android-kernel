// SPDX-License-Identifier: GPL-2.0-only
/* Only linked into the disposable QEMU init, never the Tulip ramdisk. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <stdbool.h>
#include <stdio.h>
#include <dirent.h>
#include <endian.h>
#include <linux/dma-buf.h>
#include <linux/dma-heap.h>
#include <linux/loop.h>
#include <linux/qrtr.h>
#include <poll.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <sys/syscall.h>
#include <sys/utsname.h>
#include <sys/wait.h>
#include <unistd.h>
#include "../tulip-early-log/firmware.h"
#include "../../compat/tulip/qseecom-abi.h"

/* The in-kernel name service answers even without a physical modem. */
bool test_tulip_qrtr(void)
{
	struct sockaddr_qrtr ns = { .sq_family = AF_QIPCRTR, .sq_node = 1, .sq_port = QRTR_PORT_CTRL };
	struct qrtr_ctrl_pkt request = { .cmd = htole32(QRTR_TYPE_NEW_LOOKUP) };
	struct qrtr_ctrl_pkt end = { .cmd = htole32(QRTR_TYPE_NEW_SERVER) }, reply;
	struct sockaddr_qrtr peer;
	socklen_t len = sizeof(peer);
	struct pollfd p = { .fd = socket(AF_QIPCRTR, SOCK_DGRAM, 0), .events = POLLIN };
	if (p.fd < 0)
		return false;
	/* An unused service receives just the end-of-list notification. */
	request.server.service = htole32(0x54455354);
	bool ok = sendto(p.fd, &request, sizeof(request), 0, (void *)&ns, sizeof(ns)) == sizeof(request) &&
		  poll(&p, 1, 3000) == 1 && (p.revents & POLLIN) &&
		  recvfrom(p.fd, &reply, sizeof(reply), MSG_DONTWAIT, (void *)&peer, &len) == sizeof(reply) &&
		  len == sizeof(peer) && peer.sq_node == ns.sq_node && peer.sq_port == ns.sq_port &&
		  !memcmp(&reply, &end, sizeof(end));
	close(p.fd);
	return ok;
}

static bool read_firmware_markers(void)
{
	const char *names[] = { "keymaster.mdt", "keymaster64.mdt", "keymaster64.b00" };
	char expected[64], data[64];

	struct statvfs fs;
	if (setgroups(0, NULL) || setgid(1000) || setuid(1000) ||
	    chdir("/vendor/firmware_mnt/image") || statvfs(".", &fs) ||
	    !(fs.f_flag & ST_RDONLY))
		return false;
	for (unsigned i = 0; i < sizeof(names) / sizeof(*names); i++) {
		struct stat st;
		if (stat(names[i], &st) || !S_ISREG(st.st_mode) ||
		    st.st_uid != 1000 || st.st_gid != 1000 || (st.st_mode & 0777) != 0440)
			return false;
		int fd = open(names[i], O_RDONLY);
		if (fd < 0)
			return false;
		int length = snprintf(expected, sizeof(expected), "Tulip fixture %s", names[i]);
		ssize_t n = read(fd, data, sizeof(data));
		close(fd);
		if (n != length || memcmp(data, expected, length))
			return false;
	}
	return true;
}

bool test_firmware_mount(void)
{
	const char *target = "/vendor/firmware_mnt";
	int image = open("/firmware.img", O_RDONLY);
	int loop = open("/dev/loop3", O_RDONLY);
	bool ok = false;

	if (image < 0 || loop < 0 || ioctl(loop, LOOP_SET_FD, image))
		goto out;
	/* Exercise Linux ownership and filename handling. The guest has no Android policy. */
	if (!mount("/dev/loop3", target, "vfat", MS_RDONLY | MS_NODEV | MS_NOSUID | MS_NOEXEC,
		   TULIP_VFAT_OPTIONS)) {
		int status;
		pid_t child = fork();
		if (!child)
			_exit(read_firmware_markers() ? 0 : 1);
		ok = child > 0 && waitpid(child, &status, 0) == child &&
		     WIFEXITED(status) && WEXITSTATUS(status) == 0;
		if (umount(target))
			ok = false;
	}
	struct tulip_firmware fw;
	if (ok)
		ok = !tulip_probe_firmware("/dev/loop3", target, &fw) &&
		     fw.keymaster == 1 && fw.keymaster64 == 1 && fw.gatekeeper == 0 &&
		     fw.cmnlib == 0 && fw.cmnlib64 == 0;
	if (ioctl(loop, LOOP_CLR_FD, 0))
		ok = false;
out:
	if (loop >= 0)
		close(loop);
	if (image >= 0)
		close(image);
	return ok;
}

/* Exercise the numeric request conversion with a real DMA-BUF mapping.
 * No physical addresses, vendor app commands or secure calls are involved. */
static bool check_qsee_window(int fd, void *page, unsigned long length)
{
	unsigned long base = (unsigned long)page;
	struct tulip_qsee_offsets offsets;
	struct tulip_qsee_window window;
	union tulip_qsee_request in = { .mem64 = {
		.fd = fd, .base = base, .length = length,
	} };
	struct stat st;

	if (fstat(fd, &st) || st.st_size != (off_t)length ||
	    tulip_qsee_window_init(&window, TULIP_QSEE_MEM64, &in, st.st_size))
		return false;
	in.cmd64 = (struct tulip_qsee_cmd64){
		.request = base + 64, .request_len = 128,
		.response = base + length - 64, .response_len = 64,
	};
	if (tulip_qsee_command(&offsets, &window, TULIP_QSEE_CMD64, &in) ||
	    offsets.request != 64 || offsets.response != length - 64)
		return false;
	in.cmd64.response_len++;
	return tulip_qsee_command(&offsets, &window, TULIP_QSEE_CMD64, &in) == -EINVAL;
}

bool test_system_heap(bool check_window)
{
	struct dma_heap_allocation_data alloc = { .len = 4096, .fd_flags = O_RDWR | O_CLOEXEC };
	struct dma_buf_sync sync = { .flags = DMA_BUF_SYNC_START | DMA_BUF_SYNC_RW };
	int heap = open("/dev/dma_heap/system", O_RDONLY);
	if (heap < 0)
		return false;
	int rc = ioctl(heap, DMA_HEAP_IOCTL_ALLOC, &alloc);
	close(heap);
	if (rc)
		return false;
	void *page = mmap(NULL, alloc.len, PROT_READ | PROT_WRITE, MAP_SHARED, alloc.fd, 0);
	bool ok = false;
	if (page != MAP_FAILED) {
		if (!ioctl(alloc.fd, DMA_BUF_IOCTL_SYNC, &sync)) {
			memset(page, 0x5a, alloc.len);
			sync.flags = DMA_BUF_SYNC_END | DMA_BUF_SYNC_RW;
			ok = !ioctl(alloc.fd, DMA_BUF_IOCTL_SYNC, &sync);
			if (ok && check_window)
				ok = check_qsee_window(alloc.fd, page, alloc.len);
		}
		munmap(page, alloc.len);
	}
	close(alloc.fd);
	return ok;
}

bool test_tulip_sensors(void)
{
	const char *modules[] = {
		"qcom_smgr", "qcom_smgr_accel", "qcom_smgr_gyro",
		"qcom_smgr_mag", "qcom_smgr_pressure", "qcom_smgr_prox",
		"qcom_sns_reg", "qcom_pd_mapper",
	};
	char path[160];

	if (access("/sys/bus/iio", F_OK))
		return false;
	for (size_t i = 0; i < sizeof(modules) / sizeof(*modules); i++) {
		const char *prefix = !i ? "qrtr:" : !strncmp(modules[i], "qcom_smgr_", 10) ?
			"platform:" : "auxiliary:";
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

static bool mount_function(const char *name, const char *options)
{
	char path[96];
	snprintf(path, sizeof(path), GADGET "b/functions/ffs.%s", name);
	if (mkdir(path, 0755) || mount(name, "/tmp", "functionfs", 0, options))
		return false;
	bool ok = !access("/tmp/ep0", F_OK);
	return !umount("/tmp") && !rmdir(path) && ok;
}

bool test_usb_class(void)
{
	if (mkdir("/config", 0755) || mount("configfs", "/config", "configfs", 0, NULL))
		return false;
	bool ok = !mkdir(GADGET "a", 0755) && !mkdir(GADGET "b", 0755) &&
		  mount_function("adb", "uid=2000,gid=2000") &&
		  mount_function("mtp", "rmode=0770,fmode=0660,uid=1024,gid=1024,no_disconnect=1") &&
		  mount_function("ptp", "rmode=0770,fmode=0660,uid=1024,gid=1024,no_disconnect=1") &&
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
