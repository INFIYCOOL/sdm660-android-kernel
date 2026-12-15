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
#include <stdatomic.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <linux/android/binder.h>
#include <linux/android/binderfs.h>
#include <linux/reboot.h>
#include <linux/userfaultfd.h>
#include <unistd.h>

#ifdef TULIP_TEST_FSCRYPT
bool test_fscrypt(const char *type);
#endif

#ifndef F_SEAL_FUTURE_WRITE
#define F_SEAL_FUTURE_WRITE 0x0010
#endif

#define STRESS_SECONDS 25

bool test_verity_fec(void);
#ifdef TULIP_TEST_DEFAULT_KEY
bool test_default_key(void);
#endif
#ifdef TULIP_NEUTRON
bool test_tulip_storage(bool userdata);
bool test_crash_snapshot(void);
bool test_tulip_probes(void);
bool test_saved_flags(void);
bool test_tulip_sensors(void);
bool test_tulip_qrtr(void);
bool test_qrtr_transfer(void);
bool test_qrtr_upload(void);
bool test_qrtr_storage(void);
bool test_firmware_mount(void);
bool test_system_heap(bool check_window);
bool test_modules(const char *stage, const char *path);
bool test_usb_class(void);
bool test_io_controller(void);
bool test_synthetic_events(void);
#endif

static int failures;
static atomic_int stop;

static void check(int ok, const char *what)
{
	printf("%s: %s\n", ok ? "PASS" : "FAIL", what);
	if (!ok)
		failures++;
}

static int slurp(const char *path, char *buf, size_t size)
{
	int fd = open(path, O_RDONLY);
	ssize_t n = 0, total = 0;

	if (fd < 0)
		return -1;
	while (total < (ssize_t)size - 1 && (n = read(fd, buf + total, size - 1 - total)) > 0)
		total += n;
	close(fd);
	buf[total] = 0;
	return n < 0 ? -1 : (int)total;
}

static int put(const char *path, const char *text)
{
	int fd = open(path, O_WRONLY);
	ssize_t n;

	if (fd < 0)
		return -1;
	n = write(fd, text, strlen(text));
	close(fd);
	return n == (ssize_t)strlen(text) ? 0 : -1;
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

/* Android may create these three independent service contexts at boot. */
static void test_binder(void)
{
	const char *root = "/dev/binderfs";
	const char *names[] = { "binder", "hwbinder", "vndbinder" };
	int fds[] = { -1, -1, -1 };
	int control;

	if (mkdir(root, 0755) || mount("binder", root, "binder", 0, NULL)) {
		check(0, "mount Android binderfs");
		return;
	}
	control = open("/dev/binderfs/binder-control", O_RDWR | O_CLOEXEC);
	check(control >= 0, "binderfs control device opens");
	for (size_t i = 0; i < sizeof(names) / sizeof(*names); ++i) {
		char path[80], message[100];
		struct binderfs_device device = { 0 };
		struct binder_version version = { 0 };
		int manager = 0;

		snprintf(path, sizeof(path), "%s/%s", root, names[i]);
		snprintf(device.name, sizeof(device.name), "%s", names[i]);
		if (access(path, F_OK) && errno == ENOENT && control >= 0)
			ioctl(control, BINDER_CTL_ADD, &device);
		fds[i] = open(path, O_RDWR | O_CLOEXEC);
		snprintf(message, sizeof(message), "%s negotiates ABI and accepts a context manager", names[i]);
		check(fds[i] >= 0 && ioctl(fds[i], BINDER_VERSION, &version) == 0 &&
		      version.protocol_version == BINDER_CURRENT_PROTOCOL_VERSION &&
		      ioctl(fds[i], BINDER_SET_CONTEXT_MGR, &manager) == 0, message);
	}
	/* Keep all managers live until the three registrations have succeeded. */
	for (size_t i = 0; i < sizeof(fds) / sizeof(*fds); ++i)
		if (fds[i] >= 0)
			close(fds[i]);
	if (control >= 0)
		close(control);
	umount(root);
}

static void test_psi(void)
{
	const char *paths[] = { "/proc/pressure/cpu", "/proc/pressure/io", "/proc/pressure/memory" };
	char buf[512];
	for (size_t i = 0; i < sizeof(paths) / sizeof(*paths); ++i)
		check(slurp(paths[i], buf, sizeof(buf)) > 0 && strstr(buf, "some avg10=") &&
		      strstr(buf, "total="), paths[i]);
}

static void test_android_cpuset(void)
{
	const char *path = "/dev/cpuset";
	int mounted = mkdir(path, 0755) == 0 &&
		      mount("cgroup", path, "cgroup", 0, "cpuset") == 0;

	check(mounted && access("/dev/cpuset/cpuset.cpus", R_OK) == 0 &&
	      access("/dev/cpuset/cpuset.mems", R_OK) == 0,
	      "Android legacy cpuset controller exposes CPU and memory masks");
	if (mounted)
		umount(path);
	rmdir(path);
}

static void test_android_memcg(void)
{
	const char *path = "/dev/memcg";
	char usage[64];
	int mounted = mkdir(path, 0755) == 0 &&
		      mount("cgroup", path, "cgroup", 0, "memory") == 0;

	check(mounted && mkdir("/dev/memcg/test", 0755) == 0 &&
	      slurp("/dev/memcg/test/memory.usage_in_bytes", usage, sizeof(usage)) > 0 &&
	      access("/dev/memcg/test/memory.limit_in_bytes", W_OK) == 0,
	      "Android legacy memory controller exposes child usage and limits");
	if (mounted) {
		rmdir("/dev/memcg/test");
		umount(path);
	}
	rmdir(path);
}

static void test_userfaultfd(void)
{
	struct uffdio_api api = { .api = UFFD_API };
	int fd = syscall(SYS_userfaultfd, O_CLOEXEC | O_NONBLOCK | UFFD_USER_MODE_ONLY);

	check(fd >= 0 && ioctl(fd, UFFDIO_API, &api) == 0 && api.api == UFFD_API,
	      "Android userspace can negotiate the user-mode-only userfaultfd API");
	if (fd >= 0)
		close(fd);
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
		if (write(fd, "x", 1) != 1 || fsync(fd))
			break;
	}
	check(i == 20, "completed 20 writes and fsyncs");
	close(fd);
	after = fsync_total(0);
	printf("INFO: uid 0 fsync columns before=%lld after=%lld\n", before, after);
	check(after >= before + 20, "fsync counter rose by at least 20 (patch 0003)");
}

static void *churn(void *arg)
{
	unsigned int base = (unsigned int)(unsigned long)arg;
	unsigned int n = 0;
	int status;
	pid_t pid;

	while (!atomic_load(&stop)) {
		pid = fork();
		if (pid == 0)
			_exit(setuid(base + (n % 8)) == 0 ? 0 : 1);
		if (pid < 0)
			return "fork failed";
		pid_t waited;
		do {
			waited = waitpid(pid, &status, 0);
		} while (waited < 0 && errno == EINTR);
		if (waited != pid || !WIFEXITED(status) || WEXITSTATUS(status))
			return "UID child did not finish successfully";
		n++;
	}
	return n ? NULL : "no UID child ran";
}

static void *reader(void *arg)
{
	char buf[1 << 16];
	unsigned int reads = 0;

	(void)arg;
	while (!atomic_load(&stop)) {
		if (slurp("/proc/uid_io/stats", buf, sizeof(buf)) <= 0 ||
		    slurp("/proc/uid_cputime/show_uid_stat", buf, sizeof(buf)) <= 0)
			return "UID stats read failed";
		reads++;
	}
	return reads ? NULL : "no UID stats read completed";
}

static void *poker(void *arg)
{
	unsigned int n = 0;
	char cmd[64];

	(void)arg;
	while (!atomic_load(&stop)) {
		snprintf(cmd, sizeof(cmd), "%u %u", 20000 + (n % 8), n & 1);
		if (put("/proc/uid_procstat/set", cmd))
			return "UID state write failed";
		if (n % 16 == 0 && put("/proc/uid_cputime/remove_uid_range", "20000-20007"))
			return "UID range removal failed";
		n++;
		usleep(2000);
	}
	return n ? NULL : "no UID state write completed";
}

static void test_stress(void)
{
	pthread_t t[5];
	void *(*fn[5])(void *) = { churn, churn, reader, reader, poker };
	void *arg[5] = { (void *)(unsigned long)20000, (void *)(unsigned long)20000, NULL, NULL, NULL };
	int started = 0;

	printf("INFO: running five UID stress workers for %d seconds\n", STRESS_SECONDS);
	for (; started < 5; started++) {
		int err = pthread_create(&t[started], NULL, fn[started], arg[started]);
		if (err) {
			printf("INFO: pthread_create: %s\n", strerror(err));
			break;
		}
	}
	check(started == 5, "started all UID stress workers");
	sleep(STRESS_SECONDS);
	atomic_store(&stop, 1);
	for (int i = 0; i < started; i++) {
		void *result = NULL;
		int err = pthread_join(t[i], &result);
		if (err || result)
			printf("INFO: worker %d: %s\n", i, err ? strerror(err) : (char *)result);
		check(!err && !result, "UID stress worker completed its operations");
	}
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
#ifdef TULIP_NEUTRON
		/* The phone kernel has ramoops but no emulated PL011 console. */
		int fd = open("/dev/kmsg", O_WRONLY);
#else
		int fd = open("/dev/console", O_RDWR);
#endif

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
#ifdef TULIP_NEUTRON
	check(access("/initrd.image", F_OK) == -1 && errno == ENOENT &&
	      !stat("/userdata.img", &st) && st.st_size == 96 * 1024 * 1024 &&
	      !stat("/cache.img", &st) && st.st_size == 96 * 1024 * 1024 &&
	      !stat("/ext4.img", &st) && st.st_size == 128 * 1024 * 1024 &&
	      !stat("/f2fs.img", &st) && st.st_size == 128 * 1024 * 1024 &&
	      !stat("/firmware.img", &st) && st.st_size == 8 * 1024 * 1024,
	      "initramfs extracted all five full-size storage fixtures");
	check(test_modules("early", "modules.load"), "Tulip early modules inserted in Android order");
	check(test_modules("vendor", "modules.vendor"), "remaining Tulip modules inserted after early drivers");
	check(!access("/sys/class/ieee80211", F_OK), "Wi-Fi cfg80211 class registered");
	check(!access("/sys/class/bluetooth", F_OK), "Bluetooth class registered");
	check(!access("/sys/class/sound", F_OK), "ALSA sound class registered");
	check(!access("/sys/class/video4linux", F_OK), "V4L2 video class registered");
	check(test_tulip_sensors(), "Tulip sensor manager, five IIO drivers, registry and PD mapper registered");
	check(test_tulip_qrtr(), "QRTR node 1 answered a service lookup");
	check(test_qrtr_transfer(), "Tulip tqftpserv published over QRTR and completed a multi-block transfer");
	check(test_qrtr_upload(), "Tulip QRTR upload handles retries, gaps and atomic shorter replacement");
	check(test_qrtr_storage(), "Tulip RMTFS QMI sector round trip kept backing storage read-only");
	check(test_firmware_mount(), "Tulip system UID reads both Keymaster filenames on read-only VFAT");
	check(test_system_heap(false), "system DMA heap allocation, mapping and CPU synchronization");
	check(test_system_heap(true), "Tulip QSEECom ABI translates and bounds-checks an ARM64 DMA-BUF window");
	check(!access("/sys/devices/platform/soc/c0c4000.sdhci/subsystem", F_OK) &&
	      !access("/sys/bus/platform/devices/c0c4000.sdhci/of_node", F_OK),
	      "Tulip platform path matches Qualcomm vendor");
	check(test_usb_class(), "Android USB class, FunctionFS ADB/MTP/PTP mounts and gadget ID reuse");
	check(test_io_controller(), "Android legacy blkio accepts BFQ and I/O priority writes");
	check(!access("/proc/bootconfig", R_OK), "Android can open /proc/bootconfig");
	check(test_synthetic_events(), "tracefs creates and removes a synthetic event");
#endif
	check(stat("/proc/uid_io/stats", &st) == 0, "/proc/uid_io/stats exists");
	check(stat("/proc/uid_cputime/show_uid_stat", &st) == 0, "/proc/uid_cputime/show_uid_stat exists");
	check(stat("/proc/uid_procstat/set", &st) == 0, "/proc/uid_procstat/set exists");
	check(stat("/proc/net/xt_quota", &st) == 0, "/proc/net/xt_quota exists (xt_quota2 initialised)");
	check(test_verity_fec(), "dm-verity FEC recovers a damaged AVB-style data block");
#ifdef TULIP_TEST_DEFAULT_KEY
	check(test_default_key(), "dm-default-key AES-XTS vectors and direct readback");
#endif
#ifdef TULIP_TEST_FSCRYPT
	check(test_fscrypt("ext4"), "fscrypt v2 emmc_optimized on ext4");
	check(test_fscrypt("f2fs"), "fscrypt v2 emmc_optimized on f2fs");
#ifdef TULIP_NEUTRON
	check(test_crash_snapshot(), "Tulip encrypted tombstone and ANR writes on RAM snapshot preserve read-only userdata");
	check(test_tulip_storage(false), "Tulip cache F2FS 0x0499 fscrypt remount");
	check(test_tulip_storage(true), "Tulip userdata F2FS 0x1499 Unicode lookup and fscrypt remount");
	check(test_tulip_probes(), "Tulip read-only probes mount and release ext4 and both F2FS layouts");
	check(test_saved_flags(), "Tulip read-only F2FS mounts preserve saved invalid_blkaddr flags");
#endif
#endif
	test_binder();
	test_psi();
	test_android_cpuset();
	test_android_memcg();
	test_userfaultfd();
	test_memfd();
	test_fsync_counter();
	test_stress();
	printf("ANDROID-FEATURES: %s (%d failures)\n", failures ? "FAILED" : "OK", failures);
	sync();
	reboot(LINUX_REBOOT_CMD_POWER_OFF);
	for (;;)
		pause();
}
