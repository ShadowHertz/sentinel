# Build log

## Early build (before Aug 2026)
- Pi 4 set up headless: Raspberry Pi OS Lite 64-bit, SSH over `wlan0`.
- Kismet installed and running as a systemd service, fed by `gpsd`.
- **Display saga:** the 4" HDMI panel has no EDID and needed forced HDMI timings plus firmware rotation. An X11/browser kiosk came up rotated 90°/180° off with ghost X servers, so X11 was dropped entirely.
- First dashboard: a Python + `rich` text readout on the framebuffer console (tty1), themed Flipper-orange.

## Aug 15, 2026: touch works, touch UI built
- Touch enabled with the stock `ads7846` overlay. The vendor's install scripts were *not* used, because they overwrite the whole boot config.
- Confirmed pygame works on KMS/DRM with no X server, and worked out the rotation and touch-coordinate transforms.
- Discovered the panel reports **one coordinate per tap, with no motion events**, so drag and scroll are impossible. Every screen was redesigned around taps.
- Built the touch UI, validating each screen on the device:
  1. Home HUD (corner brackets, radar sweep, pulsing status dot)
  2. Start/Stop Scan, controlling the Wi-Fi and BLE data sources through the Kismet API
  3. Paginated device list with tap-to-cycle sorting
  4. Tap to lock onto a device
  5. RSSI "heartbeat" tracker with a cyan→green→orange→red proximity gradient, smoothed with an exponential moving average
- Scanning deliberately does **not** start at boot, only when START SCAN is tapped.

## Aug 18, 2026: field hotspot
- Added a third radio (RTL88x2BU) purely as an access point, set up as a NetworkManager connection profile. It's off by default and brought up manually.
- Kept completely separate from `wlan0` so the only existing remote-access path is never at risk.
- Uses a unique Wi-Fi password, never the login password, since WPA handshakes can be cracked offline from a passive capture.
- Confirmed working end to end from a phone over SSH.

## Sep 8, 2026: outdoor GPS
- Outdoor fixes kept failing. The root cause was the ALFA antenna desensing the GPS receiver.
- Moving the GPS onto a USB extension cable fixed it immediately.

## Sep 9, 2026: geotagging, UI round 2
- Proved per-device GPS tagging works end to end using Kismet's **virtual GPS source** indoors: 67 of 86 live devices were tagged within about 30 seconds.
- Found the real nested field path for device location in Kismet's own web UI code.
- Added Home-screen quick buttons (Scan, Track) and **long-press** on device rows: tap locks a device, long-press locks it and jumps to the tracker.
- Added a Device Details screen, a live GPS screen, a scan-status dot on every screen, battery % support, and idle auto-dim/sleep.
- Learned the hard way that killing the pygame process uncleanly wedges the display until a reboot.

## Oct 23, 2026: threading, field mode, log storage
- Fixed animation stutter by moving all network polling (Kismet, battery, device list, tracker, scan commands) into a background thread.
- Traced a tracker button that "didn't work" to a ~30 px touch offset, not a code bug, and gave it a more forgiving hit area.
- Rebuilt the tracker's spectrum view to plot raw dBm scaled to the recent range.
- **Field mode:** `field-on` / `field-off` / `field-status` scripts toggle a read-only overlay root filesystem, so a hard power cut can't corrupt the OS.
- Kismet logs moved to a dedicated USB stick.
- First battery board turned out to be dead; ordered a PiSugar 3 Plus.

## Late Oct 2026: encrypted capture vault
- Kismet logs now live in an encrypted vault that is locked at every boot.
- A systemd condition keeps Kismet from starting until the vault is unlocked.

## Nov 3, 2026: battery, clock, vault feedback
- PiSugar 3 Plus installed. It boots the Pi on battery, and the on-screen charge level works.
- Safe shutdown at 15% battery, so a flat battery never cuts power mid-write.
- The PiSugar's real-time clock read 2022. Set it from network time, and added `rtc-sync` (a boot service plus a 6-hour timer) so offline boots still get the right time. Files in [config/rtc-sync/](../config/rtc-sync/).
- After a reboot the UI just said "connection refused": the vault was locked, so systemd had skipped Kismet. The Home screen now says **VAULT LOCKED** or **KISMET DOWN** with the command that fixes it.
- Fixed the charging indicator, which could miss the PiSugar's second reply.

## Nov 6, 2026: alerts and follower detection
- New **Alerts** screen. Kismet already detects things like deauth floods and spoofed access points; the app now shows them, newest first, with a badge on the Home screen. Kismet's own system messages are listed in gray and don't trigger the badge.
- New **Followers** screen. The built-in Bluetooth radio only gives Kismet a device's address and name, so there's no way to recognize what a device is, like an AirTag. Instead the app asks whether a device is *following you*: it flags any device seen in 3 or more places at least 300 m apart over 10+ minutes. Tap a row to hunt it with the tracker; hold a row to mark it as your own. Location history stays in memory only, and the "mine" list is saved inside the encrypted vault.
- A simulated-walk test mode let the follower logic be tested indoors.
- The screen now dims after 2 minutes and turns off after 5, up from 30 and 90 seconds.

## Nov 2026 (in progress): cooling and touch calibration
- **Heat problem found.** After charging while scanning, the device was hot enough to burn: 70.6 °C on the Pi's main chip and 62 °C on the battery board. The stacked layout traps heat, and charging adds more. Until it's fixed, the battery is charged only while the Pi is off. See [lesson 12](lessons-learned.md).
- **Cooling parts ordered** (installed Nov 13, see below): low-profile heatsinks for the main chip, RAM and USB controller, and M2.5 standoffs and nuts. The battery board's screws had backed out and cut the power once; the new hardware fixes that and adds spacing for airflow. A 30 mm fan is on hand, but it needs a free USB port for power, since the touchscreen covers the header's 5V pins.
- **Touch calibration built, on-device test pending.** Power → **Calibrate Touch** shows five crosshairs. The app fits a correction from where the taps land and saves it, so every tap is corrected afterward. It refuses to save inconsistent taps, and with no saved calibration the app behaves exactly as before.
- **Radio research:** Kismet supports the nRF52840 for Zigbee only, so AirTag identification would need a different route ([lesson 13](lessons-learned.md)). An RTL-SDR, for 433 MHz sensors and tire-pressure IDs, is planned once cooling is done and a USB port is free.

## Nov 13, 2026: tracker spectrum view and channel lock
- Heatsinks fitted on the main chip, RAM and USB controller, and the battery board is now bolted down with M2.5 hardware. Cold baseline: 43.8 °C on the chip, 32 °C on the battery board. The battery board's charging chips still run hot when charging while scanning (57 °C), so the rule stays: charge while off.
- The tracker's spectrum view is now an ECG-style trace: a flat baseline that spikes once for each packet heard, as tall as that packet's signal on a dBm grid, with older beats fading out to the left.
- The first version showed one spike and then nothing. The Wi-Fi adapter hops through dozens of channels at 5 per second, so a device on one channel is only heard once per pass. Now, while the tracker is open on a Wi-Fi device, the app locks the adapter onto that device's channel through Kismet's `set_channel.cmd`, and restores the original hop list when you leave the tracker or stop scanning. A label shows when the lock is on. See [lesson 14](lessons-learned.md).
- The trace also shows a dim gray beat when there's no new packet, so it never looks frozen.
- The battery board's chip can drop off the I2C bus after a power cycle, until its side button is pressed. When that happened, the battery icon simply vanished, and so did low-battery safe shutdown, without any notice. Now the corner shows **BATT ?** in red, and the Home screen says to press the button.

## Next
- [x] Fit heatsinks and bolt down the battery board
- [ ] Re-measure temperatures under a 15–20 minute scan on battery, and time a full battery run
- [ ] Run the touch calibration on the device
- [ ] Real-world follower test: GPS fix while actually moving
- [ ] Finish the hold-to-mark-as-mine test (interrupted when the PiSugar's screws backed out)
- [ ] Test an offline boot with the RTC
- [ ] Check auto-dim on this panel
- [ ] Touch recalibration (edge accuracy)
- [x] `wlan0` falls back to being the field hotspot when home Wi-Fi isn't around ([scripts/wifi-fallback](../scripts/wifi-fallback))
- [ ] Field-test phone SSH over the fallback hotspot, then retire the extra hotspot dongle
- [ ] Enclosure with the GPS separated from the Wi-Fi antenna
