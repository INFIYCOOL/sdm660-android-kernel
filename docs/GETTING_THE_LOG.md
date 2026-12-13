# Getting the Tulip boot log

## Tulip retrofit on Linux 7.3.8

Run commands from the repository root. If the phone is already in recovery with ADB, try `bash scripts/capture-tulip-retrofit.sh --pstore 48a63cca` before another reboot. Recovery may expose the previous kernel log. Check the version and timestamps to identify the boot.

For a fresh test, connect a USB data cable and start the reader in a Linux terminal before booting. If access to serial ports requires sudo, run `sudo -v` in that terminal first so the password prompt does not delay capture.

```sh
bash scripts/capture-tulip-early.sh
```

With Tulip in fastboot and a bootloader supporting temporary boot, use another terminal from the same directory.

```sh
fastboot boot handoff/tulip-7.3.8/b863606/boot-tulip-qcom-firmware.img
```

The diagnostic launcher waits up to 10 seconds for `a800000.usb` and up to 12 seconds for configuration, then emits eight one-second markers after a successful bind. Look for `tulip-initlog: handing PID 1 to Android /init`. The reader matches `1d6b:0104` with serial `tulip-initlog` and product `Tulip Android early log`. It appends reconnects to the same `out/tulip-adb/early-*.log`. Stop it with Ctrl+C after the failure or reboot. Check the saved byte count. An empty file means the PC received no serial bytes. Record whether the reader ever printed `Connected`.

The Qualcomm test requires the observed Tulip eMMC layout. It marks mmcblk0 read-only in memory until reboot. If the log says `halted before Android init`, the guard could not verify that state. Restart the phone with the power button. Otherwise check for `native eMMC path verified`, successful parsing of `init.qcom.rc` and `init.target.rc`, and any errors from `mount_all`, `qseecomd`, vold or Keymaster. Read-only errors on writable partitions are expected in this test.

The latest image adds a `tulip-initlog: firmware-v1` line before the Android handoff. It checks five fixed filenames on the read-only modem VFAT volume. Save this line, including the errno. A value of 1 indicates a nonempty regular MDT file, 0 means absent and -1 means unverified. This checks metadata only. Trusted app loading still needs separate evidence.

For both the casefold and firmware builds, look for `kernel+dtb sha256 prefix 5f34af44bbff4516`. Record the two F2FS feature masks, `copies_equal`, `saved_errors`, three `read-only probe=` results and the pre-init device summary. A successful probe verifies a temporary read-only mount. No encrypted files are opened. A skipped probe with errno 22 indicates unexpected metadata, including possible disagreement between the two copies. Preserve the log and avoid repair or formatting with this diagnostic.

This stream carries kernel console messages, including Android init messages sent to kmsg. Early messages can overflow the USB console buffer. Android USB reconfiguration or a reboot can end the stream. The diagnostic gadget can also prevent Android from starting ADB. Review logs for identifiers before sharing.

The launcher prints `kernel+dtb sha256 prefix` for comparison with the [image notes](../handoff/tulip-7.3.8/b863606/README.md). This identifies the compressed kernel plus the appended Shenchao DTB. The checksum of the complete boot image includes the ramdisk as well. The `android_usb reports CONFIGURED` marker indicates a host configured the serial gadget. It says nothing about Android ADB authorization.

### Rebuild and test

To reproduce the current diagnostic from the pinned 4b94c34 image, use the ARM64 cross compiler and bsdtar. This replaces only the earlier launcher. Use a fresh output path.

```sh
mkdir -p out
python3 -I -B scripts/make-tulip-early-log.py --refresh-casefold out/boot-tulip-qcom-firmware.img
```

### Build from the kernel artifact and SDK

Use the extracted Neutron artifact from [run 49075197195](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49075197195) and the AOSP API 36 r02 ARM64 ramdisk. The builder needs bsdtar, lz4, kmod, zstd and a static ARM64 cross compiler. Use `--cc` to select the compiler. Choose a fresh output path.

```sh
bash tests/tulip-early-log/test.sh
python3 -I -B scripts/make-tulip-early-log.py --qcom-vendor \
    --kernel-dir out/neutron --sdk-ramdisk out/aosp-api36-r02-ramdisk.img \
    out/boot-tulip-qcom-casefold.img
```

Omitting both inputs selects the older `bf04c97` retrofit base with three early modules. A rebuild can differ in launcher code, timestamps and cpio metadata. Check the kernel prefix and module provenance separately.

## Older countdown images

The test init now offers three independent routes. Use any of them; send me whatever you get.
The init has since been cross-compiled for aarch64 (0 warnings under `-Wall -Wextra`) and packed into the v11 test images. None of these routes has been tried on a phone yet.

## 1. USB serial (live, most complete)
The phone should appear on the PC as a serial device (USB id 1d6b:0104, name "SDM636 mainline test") a few seconds after the kernel starts.
The init retries gadget setup every 10 seconds while the USB controller is starting. Serial writes get up to one second. A single background sender handles the tty drain on close, so the countdown and ADB snapshots can continue. Use the most recent block with both its begin and end markers.

Linux / macOS: stop ModemManager first on Linux (`sudo systemctl stop ModemManager`) or it may grab the port. Then one line:
```
while [ ! -e /dev/ttyACM0 ]; do sleep 0.2; done; stty -F /dev/ttyACM0 raw -echo; timeout 200 cat /dev/ttyACM0 | tee mainline-serial.log
```
(on macOS the port is /dev/cu.usbmodem* and `stty -f`).

Windows: Device Manager > Ports shows "USB Serial Device (COMn)". Open it in PuTTY (Serial, any speed) with Session > Logging set to "All session output",
or in PowerShell, replacing COM5 with your port:
```
$p=[System.IO.Ports.SerialPort]::new('COM5',115200); $p.Open(); while($true){ $p.ReadExisting() | Tee-Object -FilePath mainline-serial.log -Append; Start-Sleep -Milliseconds 200 }
```
The file contains repeated dumps between "KERNEL LOG BEGIN" and "KERNEL LOG END". The last complete block is the one to send.

## 2. SD card (no PC needed)
With a writable FAT or exFAT card inserted, the init writes two snapshots, one early in the countdown and one near the end. It tries the first partition, then the whole card for a partitionless filesystem. Each snapshot gets a new filename in the root directory. The first available name is `mainline-boot.log`, followed by `mainline-boot-0001.log`, `mainline-boot-0002.log`, and so on. The screen reports the filename after the write and unmount succeed.
It only uses a disk the kernel reports as type SD, never the internal eMMC. If you do not want anything written to your card, build the init with `-DNO_SD_LOG` or leave the card out.

## 3. Screen
Every 10 seconds the screen shows "LOG SUMMARY: N lines mention fail/error/warn/timeout/defer" followed by the last 16 such lines.
Photograph it. Also photograph the "STORAGE:" lines.

## What the outcome means
- "USB: serial gadget bound to ..." on screen, but no device on the PC: the cable or the PC port, or the dwc3 peripheral did not attach (the tulip dts sets dr_mode = peripheral with no extcon, which is untested).
- "USB: no UDC found" means no peripheral controller was visible at that check. A later bind message records a delayed probe.
- "SD LOG: saved N bytes": route 2 worked; read the file on a PC.
- "SD LOG: no SD card found": the kernel did not see the card (or none is inserted).

## Why pstore likely failed (unverified)
Possible causes: the restart was a cold reset, the normal kernel does not have ramoops enabled with the same layout, the bootloader reuses that RAM, or the normal OS had no root at that moment.
These routes avoid depending on any of that.

## Tulip USB ADB log image

The separately built `boot-tulip-adb.img` accepts a PC's ADB key. During the countdown,
the diagnostic init publishes the last kernel ring-buffer snapshot in RAM every ten
seconds. The USB daemon runs as UID 2000 inside a small filesystem containing that
snapshot. Its only shell command is `dmesg`.

To build from an existing Neutron artifact on a PC with the AArch64 GCC cross compiler:

```sh
mkdir -p -m 700 out/tulip-adb
# Generate once; keep the private key on the PC for subsequent builds.
test -f out/tulip-adb/adbkey || adb keygen out/tulip-adb/adbkey
scripts/make-tulip-adb-image.sh out-neutron out/tulip-adb/adbkey.pub out/tulip-adb/boot-tulip-adb.img
```

For a Tulip whose bootloader names `mdss_dsi_nt36672a_e7t_shenchao_fhdplus_video`,
use the Shenchao DTB from the same Neutron build as the kernel:

```sh
scripts/make-tulip-adb-image.sh out-neutron out/tulip-adb/adbkey.pub out/tulip-adb/boot-tulip-shenchao-adb.img shenchao
```

For a prepared bundle, run `scripts/capture-tulip-adb-log.sh` on the PC, then boot the
matching image yourself with USB connected. The helper restarts the PC's ADB server,
waits for USB serial number `tulip-diag`, and prints the path of the captured
`out/tulip-adb/tulip-kernel-*.log`. Leave it running through the countdown.
Each new snapshot updates that file atomically. If the kernel ring buffer wraps,
the helper starts another file and retains the earlier one. Ctrl+C ends capture
at any time. After the first save, it retries a lost connection for 25 seconds.
It stops its temporary session on exit. The next normal ADB command starts the usual server.
With an already authorized ADB server, use `adb -s tulip-diag pull /run/kernel.log` directly.

## Android first-stage retrofit images

Run `adb devices` on the PC and start `bash scripts/capture-tulip-retrofit.sh SERIAL` before leaving recovery. Replace SERIAL with the phone's ADB serial. Keep the terminal open. Ctrl+C stops capture. Output is saved under `out/tulip-adb/retrofit-*/` in a private directory. Each Android connection gets a separate logcat stream and a best-effort dmesg snapshot. Review logs for personal information before sharing.

The script ignores other serials. Recovery and Android can advertise different serials. If Android appears under a different serial, start another capture with that serial. If Android never exposes authorized ADB, live capture is unavailable. On returning to recovery after a disconnect, the script tries to read console-ramoops, dmesg-ramoops and last_kmsg. Use `bash scripts/capture-tulip-retrofit.sh --pstore SERIAL` for a one-time recovery check. A saved log may be absent or from another boot. Check the version and timestamps. The script does not reboot, mount storage or enable debugging.
