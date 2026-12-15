#!/usr/bin/env python3
"""Run the prepared kernel's UDC name handling against a simulated controller."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

gadget = Path(sys.argv[1]) / 'drivers/usb/gadget'
with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    for source, dest, first, after in (
        ('configfs.c', 'store.inc', 'static int unregister_gadget(', 'static ssize_t gadget_dev_desc_max_speed_show('),
        ('udc/core.c', 'match.inc', 'static int gadget_match_driver(', 'static int gadget_bind_driver('),
    ):
        text = (gadget / source).read_text()
        start = text.index(first)
        (work / dest).write_text(text[start:text.index(after, start)])
    for enabled in ('0', '1'):
        subprocess.run([os.getenv('CC', 'cc'), '-std=gnu17', '-Wall', '-Wextra', '-Werror', '-O1',
                        '-fsanitize=undefined', '-fno-sanitize-recover=all', '-I', work,
                        '-DCONFIG_ANDROID_USB_CONFIGFS_UEVENT=' + enabled, '-DEXPECT_ALIAS=' + enabled,
                        Path(__file__).with_name('tulip-usb-udc.c'), '-o', work / 'test'], check=True)
        subprocess.run([work / 'test'], check=True)
