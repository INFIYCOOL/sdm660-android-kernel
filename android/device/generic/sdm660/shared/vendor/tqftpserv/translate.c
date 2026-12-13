/*
 * Copyright (c) 2019, Linaro Ltd.
 * All rights reserved.
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted provided that the following conditions are met:
 *
 * 1. Redistributions of source code must retain the above copyright notice,
 * this list of conditions and the following disclaimer.
 *
 * 2. Redistributions in binary form must reproduce the above copyright notice,
 * this list of conditions and the following disclaimer in the documentation
 * and/or other materials provided with the distribution.
 *
 * 3. Neither the name of the copyright holder nor the names of its contributors
 * may be used to endorse or promote products derived from this software without
 * specific prior written permission.
 *
 * THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
 * AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
 * IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
 * ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
 * LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
 * CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
 * SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
 * INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
 * CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
 * ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
 * POSSIBILITY OF SUCH DAMAGE.
 */
#include <sys/stat.h>
#include <sys/types.h>
#include <dirent.h>
#include <err.h>
#include <errno.h>
#include <fcntl.h>
#include <libgen.h>
#include <limits.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#include "translate.h"

#define READONLY_PATH	"/readonly/firmware/image/"
#define READWRITE_PATH	"/readwrite/"

#ifdef TQFTP_FIXTURE
#define FIRMWARE_BASE	"./firmware/"
#define TQFTPSERV_TMP	"./files"
#elif !defined(ANDROID)
#define FIRMWARE_BASE	"/lib/firmware/"
#define TQFTPSERV_TMP	"/tmp/tqftpserv"
#else
#define FIRMWARE_BASE	"/vendor/firmware/"
#define TQFTPSERV_TMP	"/data/vendor/tmp/tqftpserv"
#endif

#define TEMP_PREFIX ".tqftp-part-"

/* Keep every component relative to its directory. Clients may request
 * subdirectories already present in a firmware set, never symlinks. */
static int parent_dir(const char *base, const char *file, char *name)
{
	char path[PATH_MAX];
	char *part, *next;
	int dir, child;

	if (strlen(file) >= sizeof(path)) {
		errno = ENAMETOOLONG;
		return -1;
	}
	strcpy(path, file);
	dir = open(base, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
	if (dir < 0)
		return -1;
	for (part = path; ; part = next + 1) {
		next = strchr(part, '/');
		if (next)
			*next = '\0';
		if (!*part || !strcmp(part, ".") || !strcmp(part, "..") ||
		    !strncmp(part, TEMP_PREFIX, sizeof(TEMP_PREFIX) - 1) ||
		    strlen(part) > NAME_MAX) {
			close(dir);
			errno = EINVAL;
			return -1;
		}
		if (!next) {
			strcpy(name, part);
			return dir;
		}
		child = openat(dir, part, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
		close(dir);
		if (child < 0)
			return -1;
		dir = child;
	}
}

static int open_regular(const char *base, const char *file)
{
	char name[NAME_MAX + 1];
	struct stat st;
	int dir = parent_dir(base, file, name);
	int fd;

	if (dir < 0)
		return -1;
	fd = openat(dir, name, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
	close(dir);
	if (fd >= 0 && (fstat(fd, &st) || !S_ISREG(st.st_mode))) {
		close(fd);
		errno = EINVAL;
		return -1;
	}
	return fd;
}

/**
 * translate_readonly() - open "file" residing with remoteproc firmware
 * @file:	file requested, stripped of "/readonly/image/" prefix
 *
 * It is assumed that the readonly files requested by the client resides under
 * /lib/firmware in the same place as its associated remoteproc firmware.  This
 * function scans through all entries under /sys/class/remoteproc and read the
 * dirname of each "firmware" file in an attempt to find, and open(2), the
 * requested file.
 *
 * As these files are readonly, it's not possible to pass flags to open(2).
 *
 * Return: opened fd on success, -1 otherwise
 */
static int translate_readonly(const char *file)
{
	char firmware_value[PATH_MAX];
	char firmware_attr[32];
	char path[PATH_MAX];
	struct dirent *de;
	int firmware_fd;
	DIR *class_dir;
	int class_fd;
	ssize_t n;
	int fd = -1;

	class_fd = open("/sys/class/remoteproc", O_RDONLY | O_DIRECTORY);
	if (class_fd < 0) {
		warn("failed to open remoteproc class");
		return -1;
	}

	class_dir = fdopendir(class_fd);
	if (!class_dir) {
		warn("failed to opendir");
		close(class_fd);
		return -1;
	}

	while ((de = readdir(class_dir)) != NULL) {
		if (!strcmp(de->d_name, ".") || !strcmp(de->d_name, ".."))
			continue;

		if (strlen(de->d_name) + sizeof("/firmware") > sizeof(firmware_attr))
			continue;
		strcpy(firmware_attr, de->d_name);
		strcat(firmware_attr, "/firmware");

		firmware_fd = openat(class_fd, firmware_attr, O_RDONLY);
		if (firmware_fd < 0)
			continue;

		n = read(firmware_fd, firmware_value, sizeof(firmware_value) - 1);
		close(firmware_fd);
		if (n <= 0 || firmware_value[n - 1] != '\n') {
			continue;
		}
		firmware_value[n - 1] = '\0';

		int length = snprintf(path, sizeof(path), "%s%s", FIRMWARE_BASE, dirname(firmware_value));
		if (length < 0 || (size_t)length >= sizeof(path))
			continue;
		fd = open_regular(path, file);
		if (fd >= 0)
			break;

		if (errno != ENOENT)
			warn("failed to open %s", path);
	}

	/* fdopendir transferred ownership of class_fd. */
	closedir(class_dir);

	return fd;
}

int translate_open(const char *path)
{
	if (!strncmp(path, READONLY_PATH, strlen(READONLY_PATH)))
		return translate_readonly(path + strlen(READONLY_PATH));
	if (!strncmp(path, READWRITE_PATH, strlen(READWRITE_PATH)))
		return open_regular(TQFTPSERV_TMP, path + strlen(READWRITE_PATH));
	errno = ENOENT;
	return -1;
}

int upload_begin(const char *path, struct tqftp_upload *upload)
{
	static unsigned int seq;
	int fd;

	if (strncmp(path, READWRITE_PATH, strlen(READWRITE_PATH))) {
		errno = EROFS;
		return -1;
	}
	if (mkdir(TQFTPSERV_TMP, 0700) && errno != EEXIST)
		return -1;
	upload->dir = parent_dir(TQFTPSERV_TMP, path + strlen(READWRITE_PATH), upload->name);
	if (upload->dir < 0)
		return -1;

	/* Keep the previous version readable until the final DATA packet. */
	snprintf(upload->temp, sizeof(upload->temp), TEMP_PREFIX "%ld-%u", (long)getpid(), seq++);
	fd = openat(upload->dir, upload->temp,
		    O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
	if (fd < 0)
		close(upload->dir);
	return fd;
}

int upload_publish(struct tqftp_upload *upload, int fd)
{
	if (fdatasync(fd) || renameat(upload->dir, upload->temp, upload->dir, upload->name))
		return -1;
	upload->temp[0] = '\0';
	return 0;
}

void upload_finish(struct tqftp_upload *upload)
{
	if (upload->temp[0])
		unlinkat(upload->dir, upload->temp, 0);
	close(upload->dir);
}
