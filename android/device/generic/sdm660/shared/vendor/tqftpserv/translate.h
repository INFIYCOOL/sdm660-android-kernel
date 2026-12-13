#ifndef __TRANSLATE_H__
#define __TRANSLATE_H__

#include <limits.h>

struct tqftp_upload {
	int dir;
	char name[NAME_MAX + 1];
	char temp[64];
};

int translate_open(const char *path);
int upload_begin(const char *path, struct tqftp_upload *upload);
int upload_publish(struct tqftp_upload *upload, int fd);
void upload_finish(struct tqftp_upload *upload);

#endif
