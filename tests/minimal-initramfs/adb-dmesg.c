/* The diagnostic ADB shell supports one read-only command. */
#include <stdio.h>
#include <string.h>

int main(int argc, char **argv)
{
	if (argc != 3 || strcmp(argv[1], "-c") || strcmp(argv[2], "dmesg")) {
		fputs("Use adb shell -T dmesg or adb pull /run/kernel.log\n", stderr);
		return 2;
	}
	FILE *log = fopen("/run/kernel.log", "r");
	if (!log) {
		perror("/run/kernel.log");
		return 1;
	}
	char buf[4096];
	size_t size;
	while ((size = fread(buf, 1, sizeof(buf), log)) != 0)
		if (fwrite(buf, 1, size, stdout) != size)
			return 1;
	return ferror(log) || fflush(stdout) != 0;
}
