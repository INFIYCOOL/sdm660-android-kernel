#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <string.h>
#include <unistd.h>
#include "rmtfs.h"

int __real_open(const char *, int, ...);
static int region_fd;

int __wrap_open(const char *name, int flags, ...)
{
	if (!strcmp(name, "/sys/class/remoteproc/"))
		name = "class";
	else if (!strcmp(name, "/sys/bus/platform/drivers/qcom-q6v5-mss/"))
		name = "driver";
	else if (!strcmp(name, "/dev/qcom_rmtfs_mem1"))
		return region_fd = __real_open("region", flags);
	else if (!strcmp(name, "/sys/class/rmtfs/qcom_rmtfs_mem1/phys_addr"))
		name = "phys_addr";
	else if (!strcmp(name, "/sys/class/rmtfs/qcom_rmtfs_mem1/size"))
		name = "size";
	else
		assert(!strcmp(name, "./modemst1") && flags == O_RDONLY);
	return __real_open(name, flags);
}

static void test_region(void)
{
	const unsigned long addr = 0x85e00000;
	const char *bad_sizes[] = { "", "-1\n", "0\n", "1g\n", "10", "80000000\n",
				   "10000000000000000\n" };
	char buf[4];
	struct rmtfs_mem *mem = rmtfs_mem_open();
	assert(mem && rmtfs_mem_alloc(mem, 4096) == addr);
	assert(rmtfs_mem_write(mem, addr + 4092, "test", 4) == 4);
	assert(rmtfs_mem_read(mem, addr + 4092, buf, 4) == 4 && !memcmp(buf, "test", 4));
	assert(rmtfs_mem_write(mem, addr + 4093, "fail", 4) == -EINVAL);
	assert(rmtfs_mem_read(mem, addr - 1, buf, 1) == -EINVAL);
	assert(rmtfs_mem_write(mem, ULONG_MAX, "fail", 4) == -EINVAL);
	assert(rmtfs_mem_read(mem, addr, buf, -1) == -EINVAL);
	rmtfs_mem_close(mem);
	for (size_t i = 0; i < sizeof(bad_sizes) / sizeof(*bad_sizes); i++) {
		int fd = __real_open("size", O_WRONLY | O_TRUNC);
		ssize_t len = strlen(bad_sizes[i]);
		assert(fd >= 0 && write(fd, bad_sizes[i], len) == len);
		close(fd);
		assert(!rmtfs_mem_open());
		assert(region_fd >= 0 && fcntl(region_fd, F_GETFD) < 0 && errno == EBADF);
	}
	assert(!unlink("phys_addr") && !rmtfs_mem_open());
	assert(fcntl(region_fd, F_GETFD) < 0 && errno == EBADF);
}

int main(void)
{
	char buf[12];
	test_region();
	assert(!storage_init(".", true, true));
	struct rmtfd *file = storage_open(1, "/boot/modem_fs1");
	assert(file);
	int id = storage_get_caller_id(file);
	assert(storage_get(1, id) == file && !storage_get(2, id));
	assert(storage_pwrite(file, "ram", 3, 8) == 3);
	assert(!storage_sync(file));
	assert(storage_pread(file, buf, sizeof(buf), 0) == sizeof(buf));
	assert(!memcmp(buf, "stock\0\0\0ram", sizeof(buf)));
	assert(storage_pwrite(file, "ram", 3, 16 * 1024 * 1024 - 1) == -1 && errno == EINVAL);
	storage_close(file);
	assert(!storage_get(1, id));
	storage_exit();

	assert(rproc_init() >= 0 && !rproc_start());
	int fd = __real_open("class/remoteproc3/state", O_RDONLY);
	assert(fd >= 0);
	for (int i = 0; i < 100; i++) {
		if (pread(fd, buf, 5, 0) == 5 && !memcmp(buf, "start", 5)) {
			close(fd);
			return 0;
		}
		usleep(10000);
	}
	return 1;
}
