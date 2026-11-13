# Lessons learned

The debugging stories behind SENTINEL: what broke, why, and what fixed it.

## 1. X11 couldn't handle the display rotation

The 4" HDMI panel has no EDID and only renders correctly with forced HDMI timings and firmware-level rotation (`display_rotate=1`). The text console honors that; **X11 does not.** A browser kiosk kept coming up rotated 90° or 180° off, with ghost X servers left behind.

**Fix:** drop X11 completely. The UI is pygame rendering directly to KMS/DRM (`SDL_VIDEODRIVER=kmsdrm`), which *does* inherit the firmware rotation. The exact working settings are in [config/boot-config.txt](../config/boot-config.txt).

**Lesson:** when the hardware only half-supports the standard stack, go lower-level instead of fighting it.

## 2. Two layers of rotation, and only one carries over

`display_rotate=1` (firmware) reaches every KMS client. But this unit's panel is mounted upside down, so the console also uses `fbcon=rotate:2`, which is **console-only**. pygame doesn't get it.

**Fix:** draw the entire UI onto an offscreen surface, then rotate it 180° once, right before each frame is shown. Touch coordinates get the matching flip: `x = (w-1) - x_raw`, `y = (h-1) - y_raw`. That was confirmed by tapping all four corners.

**Lesson:** everything goes through that one surface. Anything drawn straight to the screen skips the correction and lands in the wrong place.

## 3. This touchscreen can't drag

Across 15+ deliberate slow drags, the resistive panel (via the SDL/kmsdrm stack) reported exactly **one** settled coordinate per touch: the down and up events were identical, with zero motion events between them. Scrolling lists, sliders and swipes are impossible.

**Fix:** a tap-only design. Pagination buttons instead of scrolling, tap-to-cycle toggles, and actions fire on touch-down. Press *duration* was the only gesture left, so long-press became the second action (tap = lock a device, long-press = lock and open the tracker).

**Lesson:** test what the input hardware actually reports before designing the interaction.

## 4. The Wi-Fi antenna was jamming the GPS

Outdoor GPS fixes kept failing even with a clear sky. The ALFA adapter's antenna sat right next to the u-blox receiver and desensed it.

**Fix:** a USB extension cable to physically separate the two. The fix came in cleanly right away.

**Lesson:** in a device with several radios, placement is part of the design. The enclosure has to keep these apart.

## 5. "Pageflip -22" and the wedged display

Killing the pygame app with Ctrl+C or `kill -9` mid-frame can leave the kernel holding a stale framebuffer. The *next* app to open the display then spams `Could not queue pageflip: -22` forever, even with nothing else using the display.

It looks just like two apps fighting over the screen, but the cause and the fix are different: **a reboot clears it.** Prevention: stop the app with `pkill -TERM` so pygame can exit cleanly, and don't start a second copy over SSH while the autostarted one is running.

## 6. Testing GPS features indoors

Checking device geotagging after the fact was inconclusive. A device is only tagged if it happens to transmit while a valid fix exists, and real outdoor fix windows were short.

**Fix:** Kismet's `virtual` GPS source, a fake fixed position added alongside the real `gpsd` source. With it, 67 of 86 live devices were tagged within about 30 seconds, proving the whole pipeline works. Remove it afterward.

## 7. Find field paths in Kismet's own web UI code

Requesting a parent object like `kismet.device.base.location` through the field-selection API returns a meaningless `0`. The real values are nested several levels down. Guessing from generic docs didn't work, since field paths change between versions.

**Fix:** search the JavaScript that Kismet's own web UI ships (`/usr/share/kismet/httpd/js/`) for the field name, and copy the exact nested path it uses. See [kismet-api.md](kismet-api.md).

## 8. Corners are dead zones on resistive touch

A button placed in the top-right corner never registered a single tap, even though the code was correct. Moving it to the bottom strip fixed it.

**Lesson:** keep tappable controls at least about 20 px from any edge on this panel.

## 9. Network calls in the render loop cause stutter

The radar sweep and tracker heartbeat hitched every couple of seconds. Each frame could block on an HTTP request to Kismet or a socket read from the battery server.

**Fix:** one background thread does all the polling; the render loop only reads the latest results. To stay thread-safe without locks, lists are replaced rather than modified in place, deques are copied before iterating, and the tracker throws away a result if the locked device changed mid-request.

**Lesson:** a UI loop should never wait on the network.

## 10. "It doesn't work" can be a touch offset

A tracker button seemed dead. Logging the tap positions showed taps aimed at its center landing about 30 px low, just under the button.

**Fix:** a hit area larger than the drawn button. A full touch recalibration would fix it everywhere.

**Lesson:** log where the taps actually land before debugging the code.

## 11. A systemd condition fails silently

After a reboot, the UI showed only `Connection refused`. Kismet hadn't crashed; it had never started. The encrypted vault was locked, and a `ConditionPathIsMountPoint=` drop-in made systemd skip Kismet, logging just one line.

**Fix:** when Kismet is unreachable, the UI checks whether the vault is mounted and shows **VAULT LOCKED: sudo unlock-captures** or **KISMET DOWN: systemctl start kismet**. Since the condition is only checked at start time, unlocking the vault isn't enough: Kismet has to be started afterward.

**Lesson:** `systemctl status` showing `inactive (dead)` with a `Condition:` line means *skipped*, not *failed*. And a raw error message is a debugging task waiting to happen; translate it into the action that fixes it.

## 12. A stacked build cooks itself

Picking the device up after a charging-while-scanning session left a burn. The readings at shutdown: **70.6 °C** on the Pi's main chip and **62 °C** on the battery board's sensor. The chip sits trapped between the Pi and the touchscreen board, the battery board is mounted right against the Pi, and charging adds its own heat on top of the scan load. 62 °C is well past the roughly 45 °C limit for charging a lithium cell.

**Fix:** low-profile heatsinks are now fitted on the main chip, RAM and USB controller, and the battery board is bolted down firmly. The battery board's own charging chips still reach 57 °C when charging while scanning, and heatsinks can't safely go on them, so the rule is **charge while off, run unplugged**. A small fan is the next step if under-load temperatures are still high.

**Lesson:** check temperatures under real load, with everything stacked as it will actually be carried, before calling a build done.

## 13. Check a radio's driver before buying it

The plan was an nRF52840 dongle to pick up the Bluetooth manufacturer data that identifies AirTags. Kismet's capture source for the nRF52840 turned out to handle **Zigbee (802.15.4) only**. It even rejects Bluetooth sniffer firmware and points to the older nRF51822 source instead.

**Lesson:** read the capture tool's source, or its docs, before buying hardware for it.

## 14. A hopping radio can't follow one device

The tracker's spectrum view drew one spike when it opened, then a flat line. The spikes were honest, one per packet heard, but the Wi-Fi adapter hops through dozens of channels at 5 per second, in shuffled order. A device that stays on one channel only gets heard about once per pass, more than 10 seconds apart.

**Fix:** while the tracker is open on a Wi-Fi device, lock the adapter onto that device's channel with Kismet's `set_channel.cmd` (`{"cmd": "lock", "channel": ...}`). Restore hopping with the saved hop list (`{"cmd": "hop", "channels": [...]}`) when you leave or stop scanning. The exact commands came from Kismet's own web UI code, not from guessing.

**Lesson:** a survey radio and a tracking radio want opposite things. Hop to find a device, then hold still to follow it.
