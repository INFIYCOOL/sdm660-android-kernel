# First boot test (tulip) - procedure and how to read the result

The maintainer reported that a previous Tulip Neutron diagnostic reached the on-screen countdown. This verifies early userspace for that test. Android first-stage mount and the current image still need hardware results.
Needs the v10 changes: patch 0005 (ramoops layout), the rewritten test init, and the new default kernel command line.

If pstore produced nothing on the first attempt, `docs/GETTING_THE_LOG.md` describes the three
routes the v11 test image adds: USB serial, an SD-card file, and a photo-friendly summary.

## Before
- Battery above 50%, bootloader unlocked, USB cable to a PC with fastboot.
- Keep your original stock boot.img safe (the one you uploaded). Know the fastboot key combo (Volume Down + Power).
- Confirm the model: `getprop ro.product.model` should end in E7T (tulip). The tulip<->E7T mapping is inferred from model numbers.
- Ideally the partition backup (scripts/00-backup-partitions.sh) is done first, because the backup can help with recovery. `fastboot boot` loads the image into RAM. During the test, the init can write log files to an inserted SD card.

## Run
`fastboot boot boot-tulip-test.img`

## Reading the outcome
| What you see | Most likely meaning |
|---|---|
| fastboot prints FAILED / unknown command | this bootloader may not support `fastboot boot`. Fallback: `fastboot flash boot boot-tulip-test.img`, test, then restore with `fastboot flash boot <your stock boot.img>`. The phone can still reach fastboot with the key combo, because that does not depend on the boot partition |
| Returns to fastboot or reboots within a few seconds | the bootloader probably rejected the image or its DTB (ids / format). Note exactly what happened |
| Stays on the logo or a black screen | the kernel may be running without display. Go to the pstore step |
| Kernel text on screen, then "MAINLINE BOOT OK - restarting in N s" during the countdown, then it restarts | bootloader accepted the DTB, kernel reached userspace. This is the Phase 1 gate |
| Kernel text then a panic | read the message, photograph it, and use the pstore step |

The countdown is the outcome reported on Tulip. The other rows describe how to interpret a future test.

## Reading the kernel log with no serial cable (pstore)
The mainline tulip dts now uses the same ramoops region and layout as your stock DTBs (0xa0000000, 4 MB, console 2 MB, pmsg 2 MB), and
the test image sets `panic=5` and `ignore_loglevel` and restarts instead of powering off. After the phone restarts into your normal OS:
```
adb shell su -c 'ls -l /sys/fs/pstore'
adb shell su -c 'cat /sys/fs/pstore/console-ramoops-0' > mainline-console.log
```
Copy it immediately. The file only exists for that boot.
Limits: it needs a warm restart (a long-press power-off or battery pull loses RAM), and your normal kernel must have pstore/ramoops enabled.
Whether the bootloader preserves that RAM across the restart is not verified.

## Send back
A photo of the screen, the fastboot output, and mainline-console.log if you get one.
