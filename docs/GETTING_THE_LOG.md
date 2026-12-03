# Getting the kernel log out of the test image (no UART, pstore did not work)

The test init now offers three independent routes. Use any of them; send me whatever you get.
The init has since been cross-compiled for aarch64 (0 warnings under `-Wall -Wextra`) and packed into the v11 test images. None of these routes has been tried on a phone yet.

## 1. USB serial (live, most complete)
The phone should appear on the PC as a serial device (USB id 1d6b:0104, name "SDM636 mainline test") a few seconds after the kernel starts.
The full kernel log is sent every 10 seconds for 180 seconds, so start your capture any time during that window.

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
If an SD card is inserted, the init saves the log as `mainline-boot.log` in the root of its first partition (vfat or exfat), once about 10 s into the countdown and once near the end.
It only uses a disk the kernel reports as type SD, never the internal eMMC. If you do not want anything written to your card, build the init with `-DNO_SD_LOG` or leave the card out.

## 3. Screen
Every 10 seconds the screen shows "LOG SUMMARY: N lines mention fail/error/warn/timeout/defer" followed by the last 16 such lines.
Photograph it. Also photograph the "STORAGE:" lines.

## What the outcome means
- "USB: serial gadget bound to ..." on screen, but no device on the PC: the cable or the PC port, or the dwc3 peripheral did not attach (the tulip dts sets dr_mode = peripheral with no extcon, which is untested).
- "USB: no UDC found": dwc3 did not probe as a gadget; that itself is a useful finding.
- "SD LOG: saved N bytes": route 2 worked; read the file on a PC.
- "SD LOG: no SD card found": the kernel did not see the card (or none is inserted).

## Why pstore likely failed (unverified)
Possible causes: the restart was a cold reset, the normal kernel does not have ramoops enabled with the same layout, the bootloader reuses that RAM, or the normal OS had no root at that moment.
These routes avoid depending on any of that.
