# Using the 4.19 downstream tree as a hardware reference (2026-12-03)

Source: github.com/INFIYOP/android_kernel_xiaomi_sdm660_419, branch `back`, device trees under
`arch/arm64/boot/dts/vendor/qcom/` (tulip: `sdm636-mtp-tulip.dts` -> `xiaomi/tulip.dtsi` -> `xiaomi/longcheer/...`).
Only read, never copied into the mainline tree. Compared by reading and by script; nothing built or run.

## Confirmed identical to mainline (so these are NOT where a boot problem would come from)
| Item | 4.19 | mainline tulip dts / driver |
|---|---|---|
| Bootloader ids | board-id <0x40008 0>, pmic-id <0x1001b 0x101011a ...>, <0x1001b 0x201011a ...> | same (patch 0004) |
| Panel timings (Tianma E7T, NT36672A) | h 100/28/120, v 10/3/8, 60 Hz, 1080x2280 | identical in `tianmaplus_e7t_tulip_mode` |
| Panel init commands | 29 DSI writes ending 11 (80 ms), b0 01, 35 00, 51 ff, 53 2c, 55 00, 29 | byte-for-byte the same sequence in the tulip path of `lavender_tulip_init_cmds` |
| Panel off sequence | 28 (20 ms), 10 (120 ms) | same |
| Touch (Novatek) | irq gpio 67 rising, reset gpio 66, supply pm660_l11, 1080x2280 | same gpios and supply (vreg_l11a_1p8) |
| TAS2557 amplifier | i2c_6, 0x4c, reset gpio 77, irq gpio 73, supply pm660l_l6 | same (vreg_l6b_1p8) |
| SD card detect | gpio 54, active HIGH (Xiaomi override of the Qualcomm active LOW) | same |
| Hall sensor | gpio 75 | lid switch on gpio 75 |
| ramoops (pstore) | 0xa0000000, 4 MiB, console 2 MiB, pmsg 2 MiB, no dmesg records | same since patch 0005 |

## Differences worth knowing (not necessarily bugs)
1. **Panel reset timing.** 4.19 uses reset high 1 ms, low 5 ms, high 15 ms. Mainline holds 200 ms / 200 ms; the driver comment says it was raised because of "white screen sometimes" on AOSP. A workaround, not a bug.
2. **Touch address.** 4.19 probes the Novatek at i2c 0x62; mainline `touchscreen@1` uses reg 0x1 (what the mainline novatek-nvt-ts binding expects). If touch ever fails on hardware, 0x62 is the first thing to try.
3. **Only one of three tulip panel variants is supported.** 4.19 has three E7T panels:
   - Tianma NT36672A: supported by mainline.
   - Shenchao NT36672A: same timings and reset as Tianma, but only 12 init commands: it lacks the 17 register writes in the 0xff20 / 0xff24 / 0xff26 pages. Mainline's `shenchao` branch in the driver is for lavender and does not match this. Not supported.
   - BOE FT8719 (FocalTech): different IC. Timings h 124/4/60, v 115/4/12; reset 1/4, 0/1, 1/11 ms; different init (starts `ff 87 19 01`); touch is a FocalTech at i2c 0x38 (reset gpio 66, irq gpio 67). No mainline driver in this tree. Not supported.
   On a Shenchao or BOE unit the mainline display driver would not light the panel; the bootloader's framebuffer can still show the early test screen.
4. **Amplifier variants.** 4.19 also lists max98927@3a and tfa98xx@34 on i2c_6 for other SKUs; mainline only has the TAS2557.
5. **Charger / USB.** 4.19 marks tulip's charger `qcom,micro-usb` (micro-USB, no ID pin). Mainline sets dr_mode = peripheral without extcon: consistent with that, still untested.

## Find out which panel your phone has (run on the phone's normal OS)
```
adb shell su -c 'cat /proc/cmdline' | tr ' ' '\n' | grep -i -E 'panel|lcd'
adb shell su -c 'dmesg' | grep -i -E 'dsi_panel|mdss_dsi|panel name|nt36672|ft8719|nvt|fts'
```
A Tianma or Shenchao NT36672A unit shows `nt36672a` (and the Novatek touch); a BOE unit shows `ft8719`.
Your own boot test showed the countdown on screen, but the simple framebuffer set up by the bootloader would show that on any panel, so this still needs checking.

## Suggested next steps from this comparison
- Read the panel name above. If it is Tianma, nothing to do. If Shenchao, add a tulip-Shenchao init sequence (12 commands) as a new compatible; if BOE, a new FT8719 panel driver plus FocalTech touch is needed.
- Keep the 4.19 tree as the first place to look whenever a mainline node has no obvious value (gpio numbers, regulator ranges, i2c addresses).
- Not yet compared: regulators (voltage ranges), pinctrl groups, charger/fuel-gauge battery profiles (`fg-gen3-batterydata-l6660*`), haptics (ERM, square wave), camera sensors, audio routing.
