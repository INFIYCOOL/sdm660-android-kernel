"""Publish a staged directory on the same Linux filesystem in one rename."""
import ctypes
import os
import sys

source, target = sys.argv[1:]
if not os.path.lexists(target):
    os.rename(source, target)
else:
    libc = ctypes.CDLL(None, use_errno=True)
    # renameat2(AT_FDCWD, source, AT_FDCWD, target, RENAME_EXCHANGE)
    if libc.renameat2(-100, os.fsencode(source), -100, os.fsencode(target), 2):
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err), target)
