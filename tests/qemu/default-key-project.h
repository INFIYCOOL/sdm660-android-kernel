/* SPDX-License-Identifier: GPL-2.0-only */
/* Only the disposable F2FS fixture. Read quota state; never set quota limits. */
#include <sys/quota.h>

#define FIXTURE_PROJECT_ID 4242

struct project_usage {
	struct if_dqblk baseline;
	struct if_dqblk written;
};

static bool project_read_usage(struct if_dqblk *usage)
{
	unsigned int format = 0;

	/* Also fails if accounting was skipped due to quota corruption. */
	if (quotactl(QCMD((unsigned int)Q_GETFMT, PRJQUOTA), MAPPER, 0, (void *)&format))
		return false;
	if (format != QFMT_VFS_V1) {
		errno = EOPNOTSUPP;
		return false;
	}
	memset(usage, 0, sizeof(*usage));
	if (quotactl(QCMD((unsigned int)Q_GETQUOTA, PRJQUOTA), MAPPER,
		     FIXTURE_PROJECT_ID, (void *)usage))
		return false;
	if ((usage->dqb_valid & (QIF_USAGE | QIF_LIMITS)) != (QIF_USAGE | QIF_LIMITS)) {
		errno = EILSEQ;
		return false;
	}
	return true;
}

static bool project_file_id(int file)
{
	struct fsxattr attr = {0};

	if (ioctl(file, FS_IOC_FSGETXATTR, &attr))
		return false;
	if (attr.fsx_projid != FIXTURE_PROJECT_ID) {
		errno = EILSEQ;
		return false;
	}
	return true;
}

static bool project_assign(int file)
{
	struct fsxattr attr = {0};
	struct stat st;

	if (fstat(file, &st) || !S_ISREG(st.st_mode)) {
		errno = EINVAL;
		return false;
	}
	/* Preserve flags and extent hints; change only this regular file's ID. */
	if (ioctl(file, FS_IOC_FSGETXATTR, &attr))
		return false;
	attr.fsx_projid = FIXTURE_PROJECT_ID;
	return !ioctl(file, FS_IOC_FSSETXATTR, &attr) && project_file_id(file);
}

static bool project_usage_increased(const struct if_dqblk *baseline,
				    const struct if_dqblk *usage)
{
	/* Charges include filesystem metadata; do not assume 64 KiB or any
	 * fixed block count. Both accounting dimensions must actually grow.
	 * Also confirm that every quota limit retained its baseline value. */
	if (usage->dqb_curspace <= baseline->dqb_curspace ||
	    usage->dqb_curinodes <= baseline->dqb_curinodes ||
	    usage->dqb_bhardlimit != baseline->dqb_bhardlimit ||
	    usage->dqb_bsoftlimit != baseline->dqb_bsoftlimit ||
	    usage->dqb_ihardlimit != baseline->dqb_ihardlimit ||
	    usage->dqb_isoftlimit != baseline->dqb_isoftlimit) {
		errno = EILSEQ;
		return false;
	}
	return true;
}

static bool project_record_write(int root, struct project_usage *project)
{
	return !syncfs(root) && project_read_usage(&project->written) &&
	       project_usage_increased(&project->baseline, &project->written);
}

static bool project_check_remount(int root, const struct project_usage *project)
{
	struct if_dqblk restored;
	int file = openat(root, "encrypted/" SAMPLE_LOOKUP, O_RDONLY);
	bool ok;

	if (file < 0)
		return false;
	ok = project_file_id(file);
	close(file);
	if (!ok || syncfs(root) || !project_read_usage(&restored) ||
	    !project_usage_increased(&project->baseline, &restored))
		return false;
	printf("DEFAULT-KEY-F2FS: project %u usage bytes=%" PRIu64 "/%" PRIu64 "/%" PRIu64
	       " inodes=%" PRIu64 "/%" PRIu64 "/%" PRIu64 " (baseline/write/remount)\n",
	       FIXTURE_PROJECT_ID,
	       (uint64_t)project->baseline.dqb_curspace, (uint64_t)project->written.dqb_curspace,
	       (uint64_t)restored.dqb_curspace,
	       (uint64_t)project->baseline.dqb_curinodes, (uint64_t)project->written.dqb_curinodes,
	       (uint64_t)restored.dqb_curinodes);
	puts("DEFAULT-KEY-F2FS: project quota accounting after remount");
	return true;
}
