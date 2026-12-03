/* QEMU init that exercises the Android-only kernel features we ported, to find bugs before a phone does.
 * Static aarch64 (aarch64-linux-gnu-gcc -static -pthread). Runs as /init in a bare initramfs on QEMU "virt".
 *
 * What it covers:
 *   - memfd_create + sealing (replacement for ashmem)
 *   - the fsync counter (patch 0003) via /proc/uid_io/stats (patch 0002)
 *   - /proc/uid_cputime, /proc/uid_io, /proc/uid_procstat/set, remove_uid_range
 *   - the sched_process_exit probe in uid_sys_stats under many concurrent exits from several uids
 *   - /proc/net/xt_quota exists (xt_quota2 init succeeded)
 * Bugs show up in the kernel log, not here: run it on a kernel built with configs/debug-qemu.fragment
 * (lockdep, DEBUG_ATOMIC_SLEEP, KASAN) and scan the console with tests/qemu/run-qemu.sh.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <linux/reboot.h>
#include <unistd.h>

#ifndef F_SEAL_FUTURE_WRITE
#define F_SEAL_FUTURE_WRITE 0x0010
#endif

#define STRESS_SECONDS 25

static int failures;
static volatile int stop;

static void check(int ok, const char *what)
{
	printf("%s: %s\n", ok ? "PASS" : "FAIL", what);
	if (!ok)
		failures++;
}

static int slurp(const char *path, char *buf, size_t size)
{
	int fd = open(path, O_RDONLY);
	ssize_t n, total = 0;

	if (fd < 0)
		return -1;
	while (total < (ssize_t)size - 1 && (n = read(fd, buf + total, size - 1 - total)) > 0)
		total += n;
	close(fd);
	buf[total] = 0;
	return (int)total;
}

static int put(const char *path, const char *text)
{
	int fd = open(path, O_WRONLY);
	ssize_t n;

	if (fd < 0)
		return -1;
	n = write(fd, text, strlen(text));
	close(fd);
	return n < 0 ? -1 : 0;
}

/* Sum of the last two numbers on the line for this uid in /proc/uid_io/stats (the fsync columns). */
static long long fsync_total(unsigned int uid)
{
	static char buf[1 << 16];
	char key[32];
	char *line, *save = NULL;
	long long a = -1, b = -1;

	if (slurp("/proc/uid_io/stats", buf, sizeof(buf)) < 0)
		return -1;
	snprintf(key, sizeof(key), "%u ", uid);
	for (line = strtok_r(buf, "\n", &save); line; line = strtok_r(NULL, "\n", &save)) {
		char *p, *tok, *s2 = NULL;
		long long last = -1, prev = -1;

		if (strncmp(line, key, strlen(key)) != 0)
			continue;
		p = line;
		for (tok = strtok_r(p, " ", &s2); tok; tok = strtok_r(NULL, " ", &s2)) {
			prev = last;
			last = atoll(tok);
		}
		a = prev;
		b = last;
		break;
	}
	return (a < 0 || b < 0) ? -1 : a + b;
}

static void test_memfd(void)
{
	char buf[16];
	int fd = memfd_create("ashmem-replacement", MFD_CLOEXEC | MFD_ALLOW_SEALING);

	check(fd >= 0, "memfd_create");
	if (fd < 0)
		return;
	check(ftruncate(fd, 4096) == 0, "memfd ftruncate");
	check(write(fd, "hello", 5) == 5, "memfd write");
	check(fcntl(fd, F_ADD_SEALS, F_SEAL_SHRINK | F_SEAL_GROW | F_SEAL_FUTURE_WRITE) == 0, "memfd seals incl. F_SEAL_FUTURE_WRITE");
	check(pread(fd, buf, 5, 0) == 5 && !memcmp(buf, "hello", 5), "memfd read back");
	close(fd);
}

static void test_fsync_counter(void)
{
	long long before, after;
	int fd, i;

	before = fsync_total(0);
	check(before >= 0, "uid_io/stats has a line for uid 0");
	fd = open("/tmp/fsync-test", O_CREAT | O_RDWR, 0600);
	check(fd >= 0, "create /tmp/fsync-test");
	if (fd < 0)
		return;
	for (i = 0; i < 20; i++) {
		if (write(fd, "x", 1) != 1)
			break;
		fsync(fd);
	}
	close(fd);
	after = fsync_total(0);
	printf("INFO: uid 0 fsync columns before=%lld after=%lld\n", before, after);
	check(after >= before + 20, "fsync counter rose by at least 20 (patch 0003)");
}

static void *churn(void *arg)
{
	unsigned int base = (unsigned int)(unsigned long)arg;
	unsigned int n = 0;

	while (!stop) {
		pid_t pid = fork();

		if (pid == 0) {
			if (setuid(base + (n % 8)) != 0)
				_exit(1);
			_exit(0);
		}
		if (pid > 0)
			waitpid(pid, NULL, 0);
		n++;
	}
	return NULL;
}

static void *reader(void *arg)
{
	static char buf[1 << 16];

	(void)arg;
	while (!stop) {
		slurp("/proc/uid_io/stats", buf, sizeof(buf));
		slurp("/proc/uid_cputime/show_uid_stat", buf, sizeof(buf));
	}
	return NULL;
}

static void *poker(void *arg)
{
	unsigned int n = 0;
	char cmd[64];

	(void)arg;
	while (!stop) {
		snprintf(cmd, sizeof(cmd), "%u %u", 20000 + (n % 8), n & 1);
		put("/proc/uid_procstat/set", cmd);
		if (n % 16 == 0)
			put("/proc/uid_cputime/remove_uid_range", "20000-20007");
		n++;
		usleep(2000);
	}
	return NULL;
}

static void test_stress(void)
{
	pthread_t t[5];
	void *(*fn[5])(void *) = { churn, churn, reader, reader, poker };
	void *arg[5] = { (void *)(unsigned long)20000, (void *)(unsigned long)20000, NULL, NULL, NULL };
	int i;

	printf("INFO: stress for %d s: forks exiting under several uids + concurrent proc readers/writers\n", STRESS_SECONDS);
	for (i = 0; i < 5; i++)
		pthread_create(&t[i], NULL, fn[i], arg[i]);
	sleep(STRESS_SECONDS);
	stop = 1;
	for (i = 0; i < 5; i++)
		pthread_join(t[i], NULL);
	check(1, "stress finished without a hang (kernel BUG/WARN/lockdep output is judged from the console log)");
}

int main(void)
{
	struct stat st;

	mkdir("/proc", 0555);
	mkdir("/sys", 0555);
	mkdir("/dev", 0755);
	mkdir("/tmp", 01777);
	mount("proc", "/proc", "proc", 0, NULL);
	mount("sysfs", "/sys", "sysfs", 0, NULL);
	mount("devtmpfs", "/dev", "devtmpfs", 0, NULL);
	mount("tmpfs", "/tmp", "tmpfs", 0, NULL);

	/* The initramfs holds only this binary, so stdio is closed until /dev/console is opened here. */
	{
		int fd = open("/dev/console", O_RDWR);

		if (fd >= 0) {
			dup2(fd, 0);
			dup2(fd, 1);
			dup2(fd, 2);
			if (fd > 2)
				close(fd);
		}
		setvbuf(stdout, NULL, _IOLBF, 0);
	}

	printf("ANDROID-FEATURES: start\n");
	check(stat("/proc/uid_io/stats", &st) == 0, "/proc/uid_io/stats exists");
	check(stat("/proc/uid_cputime/show_uid_stat", &st) == 0, "/proc/uid_cputime/show_uid_stat exists");
	check(stat("/proc/uid_procstat/set", &st) == 0, "/proc/uid_procstat/set exists");
	check(stat("/proc/net/xt_quota", &st) == 0, "/proc/net/xt_quota exists (xt_quota2 initialised)");
	test_memfd();
	test_fsync_counter();
	test_stress();
	printf("ANDROID-FEATURES: %s (%d failures)\n", failures ? "FAILED" : "OK", failures);
	sync();
	reboot(LINUX_REBOOT_CMD_POWER_OFF);
	for (;;)
		pause();
}
