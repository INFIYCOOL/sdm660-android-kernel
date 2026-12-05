/* USB ADB for the keyed Tulip test ramdisk. Called before binding the UDC. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mount.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#define SHELL_ID 2000
#define FFS "/adb/dev/usb-ffs/adb"
#define GADGET "/sys/kernel/config/usb_gadget/g1"
#define FUNCTION GADGET "/functions/ffs.adb"
#define LINK GADGET "/configs/c.1/ffs.adb"

static int mount_once(const char *type, const char *source, const char *path,
		      const char *options)
{
	return mount(source, path, type, MS_NOSUID | MS_NOEXEC, options) == 0 || errno == EBUSY;
}

static void run_daemon(void)
{
	int fd = open("/dev/null", O_RDWR);
	if (fd < 0)
		_exit(1);
	for (int i = 0; i <= 2; i++)
		if (dup2(fd, i) < 0)
			_exit(1);
	if (fd > 2)
		close(fd);
	if (chroot("/adb") || chdir("/") || setgroups(0, NULL) ||
	    setgid(SHELL_ID) || setuid(SHELL_ID) ||
	    prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0))
		_exit(1);
	setenv("PATH", "/bin", 1);
	setenv("SHELL", "/bin/log-reader", 1);
	execl("/bin/sdbd", "sdbd", "--authfile", "/adb_keys", (char *)NULL);
	_exit(1);
}

int prepare_adb(void)
{
	static pid_t daemon_pid;
	if ((mkdir(FUNCTION, 0755) && errno != EEXIST) ||
	    !mount_once("functionfs", "adb", FFS, "uid=2000,gid=2000") ||
	    (symlink(FUNCTION, LINK) && errno != EEXIST))
		goto fallback;
	if (daemon_pid > 0 && waitpid(daemon_pid, NULL, WNOHANG) != 0)
		daemon_pid = 0;
	if (daemon_pid <= 0) {
		daemon_pid = fork();
		if (!daemon_pid)
			run_daemon();
		if (daemon_pid < 0)
			goto fallback;
	}
	/* Endpoint files appear when the daemon submits its descriptors and strings. */
	for (int i = 0; i < 50; i++) {
		if (access(FFS "/ep2", F_OK) == 0)
			return 1;
		if (waitpid(daemon_pid, NULL, WNOHANG) != 0) {
			daemon_pid = 0;
			break;
		}
		usleep(100000);
	}
fallback:
	if (daemon_pid > 0) {
		kill(daemon_pid, SIGKILL);
		waitpid(daemon_pid, NULL, 0);
		daemon_pid = 0;
	}
	unlink(LINK);
	return 0;
}

/* The shell cannot read restricted dmesg. Publish a complete snapshot in RAM. */
void publish_adb_log(const char *log, size_t length)
{
	FILE *file = fopen("/adb/run/kernel.log.new", "w");
	if (!file)
		return;
	int complete = fwrite(log, 1, length, file) == length;
	if (fclose(file) == 0 && complete && rename("/adb/run/kernel.log.new", "/adb/run/kernel.log") == 0)
		return;
	unlink("/adb/run/kernel.log.new");
}
