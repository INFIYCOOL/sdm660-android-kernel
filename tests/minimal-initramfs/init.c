/* Minimal static init for a mainline boot test. MUST be built for aarch64 (aarch64-linux-gnu-gcc -static).
 *
 * After entering userspace, report which Android partition labels the kernel sees
 * on internal eMMC. Read sysfs only, since this ramdisk has no Android ueventd.
 *
 * The phone has no serial console, so the result is kept in three places:
 *   - the screen (/dev/console and /dev/tty0), repeated for 60 seconds so it can be read or photographed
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
 *   2. SD card: the log is saved as mainline-boot.log on the first partition of a card the kernel reports as type SD.
 *      It never touches the internal eMMC. Build with -DNO_SD_LOG to disable.
 *   3. Screen: a summary of the last lines containing fail/error/warn/timeout/defer, easy to photograph.
 * The countdown is COUNTDOWN_SECONDS (default 180) so there is time to attach a serial terminal.
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/klog.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/reboot.h>
#include <linux/reboot.h>

static void say(const char *msg)
{
	static const char *const sinks[] = { "/dev/kmsg", "/dev/console", "/dev/tty0" };
	char line[512];
	int i, fd, n;

	for (i = 0; i < 3; i++) {
		fd = open(sinks[i], O_WRONLY | O_NOCTTY);
		if (fd < 0)
			continue;
		n = snprintf(line, sizeof(line), "%s%s\n", i == 0 ? "<5>init: " : "", msg);
		if (write(fd, line, n) < 0) { /* nothing useful to do */ }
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
static void report_storage(const char *block_class)
{
	struct dirent *entry, *partition;
	DIR *disks = opendir(block_class);
	int found = 0;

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
				system |= !strcmp(line, "PARTNAME=system\n");
				vendor |= !strcmp(line, "PARTNAME=vendor\n");
				super |= !strcmp(line, "PARTNAME=super\n");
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
	return n < 0 ? -1 : 0;
}

/* CDC-ACM serial gadget through configfs. Returns 0 when bound to a UDC. */
static int usb_serial_up(void)
{
	char udc[128] = "", m[192];
	struct dirent *e;
	DIR *d;

	mkdir("/sys/kernel/config", 0755);
	if (mount("configfs", "/sys/kernel/config", "configfs", 0, NULL) < 0)
		say("USB: configfs mount failed (maybe already mounted), continuing");
	if (mkdir(GADGET, 0755) < 0 && access(GADGET, F_OK) != 0) {
		say("USB: cannot create gadget (configfs or USB_CONFIGFS missing)");
		return -1;
	}
	write_file(GADGET "/idVendor", "0x1d6b");
	write_file(GADGET "/idProduct", "0x0104");
	mkdir(GADGET "/strings/0x409", 0755);
	write_file(GADGET "/strings/0x409/manufacturer", "sdm660-port");
	write_file(GADGET "/strings/0x409/product", "SDM636 mainline test");
	write_file(GADGET "/strings/0x409/serialnumber", "0001");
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
	if (write_file(GADGET "/UDC", udc) < 0) {
		say("USB: binding the UDC failed");
		return -1;
	}
	snprintf(m, sizeof(m), "USB: serial gadget bound to %s (PC: /dev/ttyACM0 or a COM port)", udc);
	say(m);
	return 0;
}

/* Best effort: if no host has the port open, give up after about one second. */
static void serial_write(const char *buf, size_t len)
{
	int fd = open("/dev/ttyGS0", O_WRONLY | O_NOCTTY | O_NONBLOCK);
	size_t off = 0;
	int tries = 0;

	if (fd < 0)
		return;
	while (off < len && tries < 200) {
		size_t chunk = len - off > 512 ? 512 : len - off;
		ssize_t n = write(fd, buf + off, chunk);

		if (n > 0) {
			off += (size_t)n;
			tries = 0;
		} else {
			tries++;
			usleep(5000);
		}
	}
	close(fd);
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
#endif

static void save_log_to_sd(const char *log, size_t len)
{
#ifndef NO_SD_LOG
	static const char *const fstypes[] = { "vfat", "exfat" };
	char disk[32], dev[64], msg[160];
	const char *cands[2];
	unsigned int c, f;
	int fd;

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
			fd = open("/mnt/mainline-boot.log", O_WRONLY | O_CREAT | O_TRUNC, 0644);
			if (fd >= 0) {
				size_t off = 0;

				while (off < len) {
					ssize_t n = write(fd, log + off, len - off);

					if (n <= 0)
						break;
					off += (size_t)n;
				}
				fsync(fd);
				close(fd);
				snprintf(msg, sizeof(msg), "SD LOG: saved %zu bytes to %s as mainline-boot.log", off, cands[c]);
				say(msg);
			} else {
				say("SD LOG: mounted the card but could not create the file");
			}
			umount("/mnt");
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
	int i, usb;

	mkdir("/dev", 0755);
	mkdir("/proc", 0555);
	mkdir("/sys", 0555);
	mount("devtmpfs", "/dev", "devtmpfs", 0, NULL);
	mount("proc", "/proc", "proc", 0, NULL);
	mount("sysfs", "/sys", "sysfs", 0, NULL);

	say("MAINLINE BOOT OK - kernel reached userspace");
	say_file("version", "/proc/version");
	say_file("cmdline", "/proc/cmdline");
	usb = usb_serial_up();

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
			char *log = read_kernel_log(&len);

			if (log) {
				show_errors(log);
				if (usb == 0) {
					serial_write("\n===== KERNEL LOG BEGIN =====\n", 30);
					serial_write(log, len);
					serial_write("\n===== KERNEL LOG END =====\n", 28);
				}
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
