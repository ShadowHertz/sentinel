# Hardware

## Parts

| Part | Model | Notes |
|---|---|---|
| Computer | Raspberry Pi 4, 8 GB | Raspberry Pi OS Lite 64-bit (Trixie), headless |
| Display | Waveshare 4" HDMI LCD, 800×480 | Resistive touch (XPT2046, `ads7846` driver). EDID-less — needs forced timings, see [config/](../config/) |
| Capture radio | ALFA USB adapter (MT7612U chipset) | Monitor mode, renamed `sniffer` via udev |
| Hotspot radio | RTL88x2BU USB dongle (AC1200) | Access point for field SSH, renamed `hotspot`. Works with the in-tree `rtw88` driver on kernel 6.18 — no DKMS needed |
| GPS | u-blox 7 USB receiver | Via `gpsd`. **Mounted on a USB extension cable** away from the Wi-Fi antenna (see below) |
| Bluetooth | Onboard (`hci0`) | BLE capture through Kismet |
| Battery + RTC | PiSugar 3 Plus, 5000 mAh (Pi 4 version) | Read through `pisugar-server` (TCP `127.0.0.1:8423`). Battery chip at I2C `0x57`, real-time clock at `0x68`. Safe shutdown at 15% |
| Cooling | Low-profile aluminum heatsinks: 14×14 mm (main chip), 14×9 mm (RAM), 9×9 mm (USB controller) | Pre-applied thermal tape. They sit in the gap under the touchscreen board, so height matters |
| Mounting | M2.5 nylon standoffs and nuts | Hold the battery board's spring pins firmly against the Pi's pads. A loose board cuts the power |
| Log storage | 64 GB USB stick, ext4 | Mounted with `nofail` so a missing stick never blocks boot. Currently unused: Kismet logs now go into the encrypted capture vault |

**Planned:** RTL-SDR (Kismet decodes 433 MHz sensors through rtl_433), a 30 mm fan (on hand; needs a free USB port for power, since the touchscreen covers the header's 5V pins), enclosure.

> The first battery board (a PiSugar 3) was dead on arrival: its I2C address flickered in and out between back-to-back scans and it could never boot the Pi. If `i2cdetect -y 1` doesn't show `0x57` steadily, suspect the board before the software.
>
> The PiSugar 3 Plus works, but its chip can drop off the bus after a power cycle: `0x57` and `0x68` both disappear and `pisugar-server` reports `I2C not connected`. A short press of the board's side button brings it back. The UI shows **BATT ?** when this happens, because low-battery safe shutdown can't work until it does.

## Three radios, three jobs

| Interface | Job | Why separate |
|---|---|---|
| `wlan0` (built-in) | Home Wi-Fi + SSH | It's the primary remote-access path. Putting it in monitor mode would lock me out. |
| `sniffer` (ALFA) | Kismet capture | Monitor mode takes the radio off any network, so it gets its own adapter. |
| `hotspot` (RTL88x2BU) | Field access point | Lets a phone SSH in anywhere, without touching `wlan0` or the capture radio. |

Interfaces are given stable names with udev rules keyed on MAC address, so `sniffer` and `hotspot` never swap places after a reboot. Template: [config/70-sentinel-net.rules.example](../config/70-sentinel-net.rules.example).

## Layout lesson: keep GPS away from the Wi-Fi antenna

The GPS couldn't get a fix outdoors until the u-blox module was moved onto a USB extension cable, physically separated from the ALFA's antenna. The Wi-Fi radio was desensing the GPS receiver. Any enclosure design has to keep these apart.

## Display notes

- The panel is physically landscape, but the firmware rotates it with `display_rotate=1`, so KMS clients (pygame) see a **480×800 portrait** screen.
- This unit's panel is mounted upside down, so the text console gets an extra `fbcon=rotate:2`. pygame doesn't inherit that console-only rotation, so the UI applies its own 180° flip in software.
- Touch targets within about 20 px of a screen edge are unreliable on this resistive panel; corner buttons can fail completely. The UI keeps buttons in the footer strip and toward the center.
