<p align="center">
  <img src="media/banner.png" alt="SENTINEL" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/status-active%20build-ff8200?style=for-the-badge&labelColor=11141c" alt="Status: active build">
  <img src="https://img.shields.io/badge/raspberry%20pi-4-00dcff?style=for-the-badge&labelColor=11141c&logo=raspberrypi&logoColor=00dcff" alt="Raspberry Pi 4">
  <img src="https://img.shields.io/badge/kismet-2025.09-39ff88?style=for-the-badge&labelColor=11141c" alt="Kismet 2025.09">
  <img src="https://img.shields.io/badge/mode-receive%20only-ff3b3b?style=for-the-badge&labelColor=11141c" alt="Receive only">
</p>

<p align="center"><b>A handheld, touchscreen, passive RF survey device. It listens — it never transmits at anyone.</b></p>

<!-- TODO: photo of the device, screen on
<p align="center">
  <img src="media/device.jpg" alt="SENTINEL device" width="70%">
</p>
-->

---

## 📡 What it does

SENTINEL is a Raspberry Pi 4 in your hand that maps the wireless world around you:

- **Wi-Fi + Bluetooth LE discovery** through [Kismet](https://www.kismetwireless.net/), using a dedicated monitor-mode adapter
- **GPS geotagging** of every device it hears
- **Touchscreen UI** built for the field: start/stop scanning, browse devices, lock onto one
- **RSSI "heartbeat" tracker**: a pulsing proximity display that goes cyan → green → orange → red as you get closer to a locked device, plus an ECG-style spectrum view where every spike is a packet heard. While tracking a Wi-Fi device, the scanner locks onto that device's channel so readings arrive continuously
- **Alerts screen**: shows what Kismet flags, like deauth floods and spoofed access points, with a badge on the Home screen
- **Follower detection**: flags any device that keeps showing up in different places as you move, a sign that something may be tracking you
- **Field hotspot** so a phone can SSH in when there's no other network
- **Runs on battery** (PiSugar 3 Plus) with on-screen charge level, clean low-battery shutdown, and a hardware clock for correct timestamps offline
- **Encrypted capture vault**: logs live in a vault that's locked at every boot; Kismet won't start until it's unlocked. Captures are encrypted at rest with AES-256-GCM (gocryptfs), the symmetric cipher CNSA 2.0 retains for the post-quantum era
- **Field mode**: a read-only root filesystem, so pulling the power can't corrupt the OS

## 🛡️ Passive only

SENTINEL is a **receive-only** survey tool, by design:

- ❌ No packet injection, no deauthentication, no handshake cracking
- ❌ No connecting to networks it discovers
- ✅ Scanning never starts on boot — only when you tap **START SCAN**
- ✅ Captures stay on the device, encrypted at rest, and are never published

Passive wireless monitoring laws vary by country and state. Use it on your own equipment, or where you're authorized.

## ✅ Build status

| Area | Status |
|---|---|
| Kismet capture (Wi-Fi monitor mode + BLE) | ✅ Working |
| GPS fix + per-device geotagging | ✅ Working |
| Touch input on the 4" HDMI panel | ✅ Working |
| Touch UI: home HUD, scan control, device list, lock-on, tracker | ✅ Working |
| Device details + live GPS screens | ✅ Working |
| Kismet alerts screen | ✅ Working |
| Follower detection | ✅ Working in simulation, real-world test pending |
| Field hotspot (separate radio) | ✅ Working |
| Autostart verified across a full cold boot | ✅ Working |
| Battery (PiSugar 3 Plus), on-screen %, low-battery safe shutdown | ✅ Working |
| Hardware clock (RTC) sync for offline boots | ✅ Installed, offline test pending |
| Encrypted capture vault + read-only "field mode" root filesystem | ✅ Working |
| Auto-dim / sleep on this panel | 🔜 Needs hardware verification |
| Cooling: heatsinks on the main chip, RAM and USB controller | ✅ Installed, under-load temperatures pending |
| Touch calibration | 🔧 Built, on-device test pending |
| Enclosure | 🔜 Planned |
| RTL-SDR (433 MHz sensors, tire-pressure IDs) | 🧪 Future |

See the **[build log](docs/build-log.md)** for the full timeline.

## 🧰 Hardware

**Three radios, three jobs**, kept separate on purpose, so scanning can never take down the only remote-access link:

| Radio | Role |
|---|---|
| Built-in Wi-Fi (`wlan0`) | Home network / SSH. Becomes the field hotspot automatically when home Wi-Fi isn't around. Never used for scanning |
| ALFA MT7612U (`sniffer`) | Monitor-mode capture for Kismet |
| RTL88x2BU USB dongle (`hotspot`) | Backup field access point, to be retired once phone SSH over `wlan0` is field-tested |

Full parts list and layout notes: **[docs/hardware.md](docs/hardware.md)**

## 🧠 How it works

```mermaid
flowchart LR
    W["ALFA adapter<br/>monitor mode"] --> K["Kismet<br/>(systemd)"]
    B["Bluetooth LE<br/>hci0"] --> K
    G["u-blox 7 GPS"] --> D["gpsd"] --> K
    K -->|REST API| UI["sentinel_ui.py<br/>pygame on KMS/DRM"]
    T["Resistive touch<br/>ads7846"] --> UI
    BAT["PiSugar 3 Plus<br/>battery + RTC"] -->|pisugar-server| UI
    K -->|logs| V[("Encrypted<br/>capture vault")]
    UI --> S["4-inch HDMI panel"]
    P["Phone"] -.->|SSH over field hotspot| PI(("Pi 4"))

    classDef radio fill:#1b1f2b,stroke:#00dcff,color:#d8dee9
    classDef core fill:#1b1f2b,stroke:#ff8200,color:#d8dee9,stroke-width:2px
    classDef io fill:#1b1f2b,stroke:#39ff88,color:#d8dee9
    class W,B,G,D radio
    class K,UI core
    class T,S,P,PI,BAT,V io
```

- The UI is **pygame rendering straight to KMS/DRM** — no X11, no desktop. (Why: see [lessons learned](docs/lessons-learned.md#1-x11-couldnt-handle-the-display-rotation).)
- All device data comes from Kismet's REST API; the endpoints that actually work on this version are documented in **[docs/kismet-api.md](docs/kismet-api.md)**.

## 🔧 Hard-won lessons

The debugging stories behind this build are in **[docs/lessons-learned.md](docs/lessons-learned.md)**, including:

- Why X11 couldn't follow the display rotation, so the UI runs directly on KMS/DRM
- Why this touchscreen can't do drag gestures, so every screen uses tap and long-press only
- How the Wi-Fi antenna was jamming the GPS
- How killing pygame the wrong way wedges the display until a reboot
- Testing GPS features indoors with Kismet's virtual GPS source
- Why the animations stuttered (network calls in the render loop) and the threading fix
- How a locked vault made Kismet silently skip startup, and the on-screen message that now explains it
- How the stacked boards trapped enough heat to burn, and the cooling fix
- Why the nRF52840 was dropped: Kismet only uses it for Zigbee
- Why a channel-hopping radio can't follow one device, and the channel lock that fixes it

## 📁 Repo layout

```
docs/     hardware, build log, lessons learned, Kismet API notes
config/   display, touch, udev, hotspot and RTC-sync settings (secrets removed)
src/      touch UI
scripts/  on-device helpers: field mode, capture vault, scanner prep, Wi-Fi fallback
media/    photos and screenshots
```

## 📄 License

[MIT](LICENSE)
