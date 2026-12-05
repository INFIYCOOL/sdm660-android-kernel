/* Minimal static init for a mainline boot test. MUST be built for aarch64 (aarch64-linux-gnu-gcc -static).
 *
 * After entering userspace, report which Android partition labels the kernel sees
 * on internal eMMC. Read sysfs only, since this ramdisk has no Android ueventd.
 *
 * The phone has no serial console, so the result is kept in three places:
 *   - the screen (/dev/console and /dev/tty0), repeated during the countdown so it can be read or photographed
 *   - the kernel log (/dev/kmsg), which the ramoops/pstore console buffer also captures
 *   - after the countdown the phone RESTARTS (warm reset) instead of powering off, so RAM is preserved and
 *     the normal OS that boots next can read the mainline kernel log from /sys/fs/pstore/console-ramoops-0
 *     (docs/FIRST_BOOT_TEST.md). Build with -DPOWER_OFF_AT_END to power off instead.
 *
 * The initramfs holds only this binary, so /dev, /proc and /sys do not exist and are created here.
 * (Without that the mounts fail, /dev/console cannot be opened, and the program prints nothing.)
 *
 * Getting the log out (docs/GETTING_THE_LOG.md), three independent ways, because pstore alone did not work:
 *   1. USB serial: a CDC-ACM gadget (/dev/ttyGS0 here, /dev/ttyACM0 on a Linux PC) receives the full kernel log every 10 s.
 *   2. SD card: each snapshot is saved in a new mainline-boot*.log file on the first partition of a card the kernel reports as type SD.
 *      It never touches the internal eMMC. Build with -DNO_SD_LOG to disable.
 *   3. Screen: a summary of the last lines containing fail/error/warn/timeout/defer, easy to photograph.
 * The countdown is COUNTDOWN_SECONDS (default 180) so there is time to attach a serial terminal.
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <time.h>
#include <sys/klog.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/reboot.h>
#include <sys/wait.h>
#include <linux/reboot.h>

static void say(const char *msg)
{
	static const char *const sinks[] = { "/dev/kmsg", "/dev/console", "/dev/tty0" };
	char line[512];
	int i, fd;

	for (i = 0; i < 3; i++) {
		fd = open(sinks[i], O_WRONLY | O_NOCTTY);
		if (fd < 0)
			continue;
		snprintf(line, sizeof(line), "%s%s\n", i == 0 ? "<5>init: " : "", msg);
		if (write(fd, line, strnlen(line, sizeof(line))) < 0) { /* nothing useful to do */ }
		close(fd);
	}
}

static void say_file(const char *label, const char *path)
{
	char buf[400], out[480];
	ssize_t n;
	int fd = open(path, O_RDONLY);

	if (fd < 0) {
		say(label);
		return;
	}
	n = read(fd, buf, sizeof(buf) - 1);
	close(fd);
	if (n < 0)
		n = 0;
	buf[n] = 0;
	if (n > 0 && buf[n - 1] == '\n')
		buf[n - 1] = 0;
	snprintf(out, sizeof(out), "%s: %s", label, buf);
	say(out);
}

/* Use the card type to exclude removable SD and match children of that disk. */
/* Identify candidate Android partitions without mounting them or replaying a
 * journal. Retrofit logical partitions can occupy a GPT partition named system.
 */
static const char *partition_signature(int fd)
{
	unsigned char magic[4];

	/* liblp keeps duplicate geometry blocks at 4096 and 8192 bytes. */
	for (off_t pos = 4096; pos <= 8192; pos += 4096)
		if (pread(fd, magic, 4, pos) == 4 && !memcmp(magic, "gDla", 4))
			return "Android LP geometry";
	if (pread(fd, magic, 4, 1024) == 4 &&
	    !memcmp(magic, "\xe2\xe1\xf5\xe0", 4))
		return "EROFS";
	if (pread(fd, magic, 2, 1080) == 2 && !memcmp(magic, "\x53\xef", 2))
		return "ext-family";
	return "unrecognized or unreadable";
}

static void report_partition(const char *node, const char *label, int *reported)
{
	char path[PATH_MAX], line[384];
	int fd;

	if (*reported)
		return;
	snprintf(path, sizeof(path), "/dev/%s", node);
	fd = open(path, O_RDONLY | O_CLOEXEC);
	if (fd < 0)
		return; /* devtmpfs may still be creating the node */
	snprintf(line, sizeof(line), "STORAGE: %s=/dev/%s signature=%s",
		 label, node, partition_signature(fd));
	close(fd);
	say(line);
	*reported = 1;
}

static void report_storage(const char *block_class)
{
	struct dirent *entry, *partition;
	DIR *disks = opendir(block_class);
	int found = 0;
	static int reported_system, reported_vendor, reported_super;

	if (!disks) {
		say("STORAGE: block sysfs unavailable");
		return;
	}
	while ((entry = readdir(disks))) {
		char path[PATH_MAX], line[256], extra;
		unsigned int index;
		int system = 0, vendor = 0, super = 0, userdata = 0;
		DIR *children;
		FILE *fp;

		if (sscanf(entry->d_name, "mmcblk%u%c", &index, &extra) != 1)
			continue;
		snprintf(path, sizeof(path), "%s/%s/device/type", block_class, entry->d_name);
		fp = fopen(path, "r");
		if (!fp)
			continue;
		int emmc = fgets(line, sizeof(line), fp) && !strcmp(line, "MMC\n");
		fclose(fp);
		if (!emmc)
			continue;
		found = 1;
		snprintf(path, sizeof(path), "%s/%s", block_class, entry->d_name);
		children = opendir(path);
		if (!children) {
			say("STORAGE: eMMC present, partition list unavailable");
			continue;
		}
		while ((partition = readdir(children))) {
			const char *name = partition->d_name;
			size_t prefix = strlen(entry->d_name);

			if (strncmp(name, entry->d_name, prefix) || name[prefix] != 'p')
				continue;
			snprintf(path, sizeof(path), "%s/%s/%s/uevent", block_class, entry->d_name, name);
			fp = fopen(path, "r");
			if (!fp)
				continue;
			while (fgets(line, sizeof(line), fp)) {
				if (!strcmp(line, "PARTNAME=system\n")) {
					system = 1;
					report_partition(name, "system", &reported_system);
				}
				if (!strcmp(line, "PARTNAME=vendor\n")) {
					vendor = 1;
					report_partition(name, "vendor", &reported_vendor);
				}
				if (!strcmp(line, "PARTNAME=super\n")) {
					super = 1;
					report_partition(name, "super", &reported_super);
				}
				userdata |= !strcmp(line, "PARTNAME=userdata\n");
			}
			fclose(fp);
		}
		closedir(children);
		snprintf(line, sizeof(line), "STORAGE: eMMC mmcblk%u system=%d vendor=%d super=%d userdata=%d",
			 index, system, vendor, super, userdata);
		say(line);
	}
	closedir(disks);
	if (!found)
		say("STORAGE: waiting for internal eMMC");
}

#ifndef COUNTDOWN_SECONDS
#define COUNTDOWN_SECONDS 180
#endif

#define GADGET "/sys/kernel/config/usb_gadget/g1"

#ifdef TULIP_DIAGNOSTIC_ADB
int prepare_adb(void);
void publish_adb_log(const char *log, size_t length);
#endif

/* Screen only (not /dev/kmsg), so summaries do not get appended to the kernel log they summarise. */
static void say_screen(const char *msg)
{
	static const char *const sinks[] = { "/dev/console", "/dev/tty0" };
	char line[512];
	int i, fd, n;

	for (i = 0; i < 2; i++) {
		fd = open(sinks[i], O_WRONLY | O_NOCTTY);
		if (fd < 0)
			continue;
		n = snprintf(line, sizeof(line), "%s\n", msg);
		if (n > (int)sizeof(line) - 1)
			n = sizeof(line) - 1;
		if (write(fd, line, n) < 0) { /* nothing useful to do */ }
		close(fd);
	}
}

static int write_file(const char *path, const char *val)
{
	int fd = open(path, O_WRONLY);
	ssize_t n;

	if (fd < 0)
		return -1;
	n = write(fd, val, strlen(val));
	close(fd);
	return n == (ssize_t)strlen(val) ? 0 : -1;
}

/* CDC-ACM serial gadget through configfs. Returns 0 when bound to a UDC. */
static int usb_serial_up(void)
{
	char udc[128] = "", m[192];
	struct dirent *e;
	DIR *d;

	mkdir("/sys/kernel/config", 0755);
	if (mount("configfs", "/sys/kernel/config", "configfs", 0, NULL) < 0 && errno != EBUSY) {
		say("USB: configfs mount failed");
		return -1;
	}
	if (mkdir(GADGET, 0755) < 0 && access(GADGET, F_OK) != 0) {
		say("USB: cannot create gadget (configfs or USB_CONFIGFS missing)");
		return -1;
	}
#ifdef TULIP_DIAGNOSTIC_ADB
	write_file(GADGET "/idVendor", "0x18d1");
	write_file(GADGET "/idProduct", "0x4ee7");
#else
	write_file(GADGET "/idVendor", "0x1d6b");
	write_file(GADGET "/idProduct", "0x0104");
#endif
	mkdir(GADGET "/strings/0x409", 0755);
	write_file(GADGET "/strings/0x409/manufacturer", "sdm660-port");
	write_file(GADGET "/strings/0x409/product", "SDM636 mainline test");
#ifdef TULIP_DIAGNOSTIC_ADB
	write_file(GADGET "/strings/0x409/serialnumber", "tulip-diag");
#else
	write_file(GADGET "/strings/0x409/serialnumber", "0001");
#endif
	mkdir(GADGET "/configs/c.1", 0755);
	mkdir(GADGET "/configs/c.1/strings/0x409", 0755);
	write_file(GADGET "/configs/c.1/strings/0x409/configuration", "serial");
	mkdir(GADGET "/functions/acm.usb0", 0755);
	if (symlink(GADGET "/functions/acm.usb0", GADGET "/configs/c.1/acm.usb0") < 0 && access(GADGET "/configs/c.1/acm.usb0", F_OK) != 0) {
		say("USB: could not link the acm function");
		return -1;
	}
	d = opendir("/sys/class/udc");
	if (d) {
		while ((e = readdir(d))) {
			if (e->d_name[0] == '.')
				continue;
			snprintf(udc, sizeof(udc), "%.*s", (int)sizeof(udc) - 1, e->d_name);
			break;
		}
		closedir(d);
	}
	if (!udc[0]) {
		say("USB: no UDC found (dwc3 gadget did not probe)");
		return -1;
	}
#ifdef TULIP_DIAGNOSTIC_ADB
	int adb_ready = prepare_adb();
#endif
	if (write_file(GADGET "/UDC", udc) < 0) {
		say("USB: binding the UDC failed");
		return -1;
	}
#ifdef TULIP_DIAGNOSTIC_ADB
	say(adb_ready ? "ADB: USB configured; use adb pull /run/kernel.log" :
			"ADB: setup failed; USB serial available");
#endif
	snprintf(m, sizeof(m), "USB: serial gadget bound to %s (PC: /dev/ttyACM0 or a COM port)", udc);
	say(m);
	return 0;
}

/* Bound writes. The gadget driver may still wait for buffered bytes on close. */
static long long monotonic_ms(void)
{
	struct timespec ts;

	if (clock_gettime(CLOCK_MONOTONIC, &ts))
		return -1;
	return (long long)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

static void serial_log(const char *log, size_t len)
{
	static const char begin[] = "\n===== KERNEL LOG BEGIN =====\n";
	static const char end[] = "\n===== KERNEL LOG END =====\n";
	const char *parts[] = { begin, log, end };
	size_t sizes[] = { sizeof(begin) - 1, len, sizeof(end) - 1 };
	long long start = monotonic_ms();
	int fd = open("/dev/ttyGS0", O_WRONLY | O_NOCTTY | O_NONBLOCK);

	if (fd < 0)
		return;
	for (size_t i = 0; i < 3; i++) {
		size_t off = 0;
		while (off < sizes[i]) {
			long long now = monotonic_ms();
			ssize_t n;

			if (start < 0 || now < 0 || now - start >= 1000)
				goto done;
			n = write(fd, parts[i] + off, sizes[i] - off);
			if (n > 0) {
				off += (size_t)n;
			} else if (n < 0 && errno == EINTR) {
				continue;
			} else if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) {
				usleep(5000);
			} else {
				goto done;
			}
		}
	}
done:
	close(fd);
}

/* Only one serial dump may be in flight. gs_close can drain for 15 seconds. */
static void start_serial_log(const char *log, size_t len)
{
	static pid_t writer;
	if (writer > 0) {
		pid_t done = waitpid(writer, NULL, WNOHANG);
		if (!done || (done < 0 && errno != ECHILD))
			return;
	}
	writer = fork();
	if (writer == 0) {
		serial_log(log, len);
		_exit(0);
	}
}

static char *read_kernel_log(size_t *len)
{
	int size = klogctl(10, NULL, 0);	/* SYSLOG_ACTION_SIZE_BUFFER */
	char *buf;
	int n;

	if (size <= 0)
		size = 1 << 20;
	buf = malloc((size_t)size + 1);
	if (!buf)
		return NULL;
	n = klogctl(3, buf, size);		/* SYSLOG_ACTION_READ_ALL */
	if (n < 0) {
		free(buf);
		return NULL;
	}
	buf[n] = 0;
	*len = (size_t)n;
	return buf;
}

#define ERR_LINES 16

/* Photo-friendly: the last ERR_LINES log lines that mention a problem word. */
static void show_errors(const char *log)
{
	static const char *const words[] = {
		"fail", "error", "warn", "unable", "timeout", "defer", "cannot", "can't", "panic", "bug:", "oops", "invalid", "refused"
	};
	static char ring[ERR_LINES][140];
	unsigned int total = 0, shown, i, w;
	const char *p = log;
	char line[256], msg[96];

	while (*p) {
		size_t l = strcspn(p, "\n");
		size_t c = l < sizeof(line) - 1 ? l : sizeof(line) - 1;

		memcpy(line, p, c);
		line[c] = 0;
		for (w = 0; w < sizeof(words) / sizeof(words[0]); w++) {
			if (strcasestr(line, words[w])) {
				snprintf(ring[total % ERR_LINES], sizeof(ring[0]), "%.*s",
					 (int)sizeof(ring[0]) - 1, line);
				total++;
				break;
			}
		}
		p += l;
		if (*p == '\n')
			p++;
	}
	snprintf(msg, sizeof(msg), "== LOG SUMMARY: %u lines mention fail/error/warn/timeout/defer ==", total);
	say_screen(msg);
	shown = total < ERR_LINES ? total : ERR_LINES;
	for (i = 0; i < shown; i++)
		say_screen(ring[(total - shown + i) % ERR_LINES]);
}

#ifndef NO_SD_LOG
/* Only a disk the kernel reports as type "SD" is ever used: the internal eMMC holds the phone's real partitions. */
static int find_sd_disk(char *disk, size_t size)
{
	struct dirent *e;
	DIR *d = opendir("/sys/class/block");
	char path[PATH_MAX], type[16], extra;
	unsigned int idx;
	FILE *fp;
	int found = 0;

	if (!d)
		return 0;
	while (!found && (e = readdir(d))) {
		if (sscanf(e->d_name, "mmcblk%u%c", &idx, &extra) != 1)
			continue;
		snprintf(path, sizeof(path), "/sys/class/block/%s/device/type", e->d_name);
		fp = fopen(path, "r");
		if (!fp)
			continue;
		if (fgets(type, sizeof(type), fp) && !strcmp(type, "SD\n")) {
			snprintf(disk, size, "%.*s", (int)size - 1, e->d_name);
			found = 1;
		}
		fclose(fp);
	}
	closedir(d);
	return found;
}
/* Allocate a fresh filename even when early userspace has no wall clock. */
static int save_snapshot(const char *directory, const char *log, size_t len,
			 char *filename, size_t capacity)
{
	int dir = open(directory, O_RDONLY | O_DIRECTORY);
	int fd = -1, error = 0;
	size_t off = 0;

	if (dir < 0)
		return -1;
	for (unsigned int i = 0; i <= 9999; i++) {
		int n = i ? snprintf(filename, capacity, "mainline-boot-%04u.log", i)
			  : snprintf(filename, capacity, "mainline-boot.log");
		if (n < 0 || (size_t)n >= capacity) {
			error = ENAMETOOLONG;
			break;
		}
		fd = openat(dir, filename, O_WRONLY | O_CREAT | O_EXCL, 0644);
		if (fd >= 0 || errno != EEXIST)
			break;
	}
	if (fd < 0) {
		if (!error)
			error = errno;
	} else {
		while (off < len) {
			ssize_t n = write(fd, log + off, len - off);
			if (n < 0 && errno == EINTR)
				continue;
			if (n <= 0) {
				error = n < 0 ? errno : EIO;
				break;
			}
			off += (size_t)n;
		}
		if (!error && fsync(fd))
			error = errno;
		if (close(fd) && !error)
			error = errno;
		if (error)
			unlinkat(dir, filename, 0);
	}
	close(dir);
	errno = error;
	return error ? -1 : 0;
}
#endif

static void save_log_to_sd(const char *log, size_t len)
{
#ifndef NO_SD_LOG
	static const char *const fstypes[] = { "vfat", "exfat" };
	char disk[32], dev[64], msg[192], filename[40];
	const char *cands[2];
	unsigned int c, f;

	if (!find_sd_disk(disk, sizeof(disk))) {
		say("SD LOG: no SD card found");
		return;
	}
	snprintf(dev, sizeof(dev), "/dev/%sp1", disk);
	cands[0] = dev;
	cands[1] = NULL;
	mkdir("/mnt", 0755);
	for (c = 0; c < 2; c++) {
		char whole[64];

		if (c == 1) {
			snprintf(whole, sizeof(whole), "/dev/%s", disk);
			cands[1] = whole;
		}
		if (access(cands[c], F_OK) != 0)
			continue;
		for (f = 0; f < sizeof(fstypes) / sizeof(fstypes[0]); f++) {
			if (mount(cands[c], "/mnt", fstypes[f], MS_NOATIME, NULL) != 0)
				continue;
			int result = save_snapshot("/mnt", log, len, filename, sizeof(filename));
			int saved_errno = errno;
			if (umount("/mnt") < 0) {
				say("SD LOG: card unmount failed; snapshot persistence unconfirmed");
			} else if (result < 0) {
				snprintf(msg, sizeof(msg), "SD LOG: save failed: %s", strerror(saved_errno));
				say(msg);
			} else {
				snprintf(msg, sizeof(msg), "SD LOG: saved %zu bytes to %s as %s", len, cands[c], filename);
				say(msg);
			}
			return;
		}
	}
	say("SD LOG: SD card present but no mountable vfat/exfat partition");
#else
	(void)log;
	(void)len;
#endif
}

int main(void)
{
	char msg[96];
	int i, usb = -1;

	mkdir("/dev", 0755);
	mkdir("/proc", 0555);
	mkdir("/sys", 0555);
	mount("devtmpfs", "/dev", "devtmpfs", 0, NULL);
	mount("proc", "/proc", "proc", 0, NULL);
	mount("sysfs", "/sys", "sysfs", 0, NULL);

	say("MAINLINE BOOT OK - kernel reached userspace");
	say_file("version", "/proc/version");
	say_file("cmdline", "/proc/cmdline");

	for (i = COUNTDOWN_SECONDS; i > 0; i--) {
#ifdef POWER_OFF_AT_END
		snprintf(msg, sizeof(msg), "MAINLINE BOOT OK - powering off in %d s", i);
#else
		snprintf(msg, sizeof(msg), "MAINLINE BOOT OK - restarting in %d s", i);
#endif
		say(msg);
		if (i % 5 == 0 || i == 1)
			report_storage("/sys/class/block");
		if (i % 10 == 0) {
			size_t len = 0;
			char *log;

			if (usb < 0)
				usb = usb_serial_up();
			log = read_kernel_log(&len);

			if (log) {
#ifdef TULIP_DIAGNOSTIC_ADB
				publish_adb_log(log, len);
#endif
				show_errors(log);
				if (usb == 0)
					start_serial_log(log, len);
				if (i == COUNTDOWN_SECONDS - 10 || i == 10)
					save_log_to_sd(log, len);
				free(log);
			}
		}
		sleep(1);
	}

	sync();
#ifdef POWER_OFF_AT_END
	reboot(LINUX_REBOOT_CMD_POWER_OFF);
#else
	reboot(LINUX_REBOOT_CMD_RESTART);
#endif
	for (;;)
		pause();
}
