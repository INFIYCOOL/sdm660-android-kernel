// SPDX-License-Identifier: GPL-2.0-only
/* Compiled with TQFTP_FIXTURE. Only use files in the disposable workspace. */
#include <assert.h>
#include <dirent.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include "translate.h"

static void check_file(const char *expected)
{
	char data[32];
	int fd = translate_open("/readwrite/test");
	assert(fd >= 0 && read(fd, data, sizeof(data)) == (ssize_t)strlen(expected));
	assert(!memcmp(data, expected, strlen(expected)));
	close(fd);
}

int main(void)
{
	struct tqftp_upload upload;
	const char *path = "/readwrite/test";
	int fd = upload_begin(path, &upload);
	assert(fd >= 0 && write(fd, "previous", 8) == 8);
	assert(!upload_publish(&upload, fd));
	close(fd);
	upload_finish(&upload);
	check_file("previous");
	fd = upload_begin(path, &upload);
	assert(fd >= 0 && write(fd, "partial", 7) == 7);
	check_file("previous");
	close(fd);
	upload_finish(&upload);
	check_file("previous");
	fd = upload_begin(path, &upload);
	assert(fd >= 0 && write(fd, "new", 3) == 3);
	assert(!upload_publish(&upload, fd));
	close(fd);
	upload_finish(&upload);
	check_file("new");

	assert(!mkdir("files/sub", 0700));
	assert(!symlink("sub", "files/link"));
	assert(!symlink("test", "files/alias"));
	assert(translate_open("/readwrite/alias") < 0);
	assert(translate_open("/readwrite/sub") < 0);
	assert(upload_begin("/readwrite/link/test", &upload) < 0);
	assert(upload_begin("/readwrite/sub/../test", &upload) < 0);
	assert(upload_begin("/readwrite//test", &upload) < 0);
	assert(upload_begin("/readonly/firmware/image/test", &upload) < 0);
	assert(upload_begin("/readwrite/.tqftp-part-reserved", &upload) < 0);
	DIR *dir = opendir("files");
	assert(dir);
	struct dirent *entry;
	while ((entry = readdir(dir)))
		assert(strncmp(entry->d_name, ".tqftp-part-", 12));
	closedir(dir);
	puts("PASS tqftpserv atomic replacement, interrupted upload and directory boundaries");
	return 0;
}
