#!/usr/bin/env python3
import os, time, json, base64, math, socket, threading, urllib.request, urllib.parse
from datetime import timedelta
from collections import deque

os.environ.setdefault("SDL_VIDEODRIVER", "kmsdrm")
import pygame

CONFIG_PATH = os.path.expanduser("~/.kismet-readout.conf")

BLACK = (0, 0, 0)
ORANGE = (255, 140, 0)
ORANGE_HI = (255, 175, 0)
ORANGE_DIM = (110, 60, 0)
GREEN = (0, 255, 90)
CYAN = (0, 255, 255)
RED = (255, 40, 40)

def load_config():
    cfg = {}
    with open(CONFIG_PATH) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            cfg[k.strip()] = v.strip()
    return cfg

cfg = load_config()
USER = cfg.get("KISMET_USER", "")
PASS = cfg.get("KISMET_PASS", "")
BASE = cfg.get("KISMET_URL", "http://localhost:2501").rstrip("/")
_auth = base64.b64encode(f"{USER}:{PASS}".encode()).decode()

def api_get(path):
    req = urllib.request.Request(BASE + path)
    req.add_header("Authorization", "Basic " + _auth)
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read().decode())

def fmt_uptime(secs):
    return str(timedelta(seconds=int(secs)))

CAPTURE_VAULT = os.path.expanduser("~/captures")

def friendly_error(err):
    """Turn a raw Kismet connection error into something actionable on a 480px screen."""
    if not os.path.ismount(CAPTURE_VAULT):
        return "VAULT LOCKED: sudo unlock-captures"
    if "refused" in err.lower():
        return "KISMET DOWN: systemctl start kismet"
    return err[:38]

def get_status():
    try:
        return api_get("/system/status.json")
    except Exception as e:
        return {"_error": friendly_error(str(e))}

def get_phys():
    try:
        return api_get("/phy/all_phys.json")
    except Exception:
        return None

def get_gps():
    try:
        return api_get("/gps/location.json")
    except Exception:
        return None

def api_post(path, fields):
    body = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(BASE + path, data=body, method="POST")
    req.add_header("Authorization", "Basic " + _auth)
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode())

DEVICE_FIELDS = [
    ["kismet.device.base.key", "key"],
    ["kismet.device.base.macaddr", "mac"],
    ["kismet.device.base.commonname", "name"],
    ["kismet.device.base.phyname", "phy"],
    ["kismet.device.base.channel", "channel"],
    ["kismet.device.base.crypt", "crypt"],
    ["kismet.device.base.signal/kismet.common.signal.last_signal", "signal"],
    ["kismet.device.base.last_time", "last_time"],
]

def get_devices():
    try:
        payload = {
            "json": json.dumps({"fields": DEVICE_FIELDS}),
            "page": 0,
            "length": 500,
        }
        resp = api_post("/devices/views/all/devices.json", payload)
        return resp.get("data", [])
    except Exception as e:
        print("device fetch error:", e, flush=True)
        return []

def get_battery_status():
    """Returns (percent, charging) -- charging is True/False/None (unknown)."""
    try:
        with socket.create_connection(("127.0.0.1", 8423), timeout=2) as s:
            s.sendall(b"get battery\nget battery_charging\n")
            # replies can arrive in separate packets; keep reading until both are in
            resp = ""
            deadline = time.time() + 1.0
            while "battery_charging:" not in resp and time.time() < deadline:
                chunk = s.recv(1024).decode(errors="ignore")
                if not chunk:
                    break
                resp += chunk
        percent, charging = None, None
        for line in resp.splitlines():
            line = line.strip()
            if line.lower().startswith("battery:"):
                percent = round(float(line.split(":", 1)[1].strip()))
            elif line.lower().startswith("battery_charging:"):
                charging = line.split(":", 1)[1].strip().lower() == "true"
        if percent is not None:
            return percent, charging
    except Exception:
        pass

    base = "/sys/class/power_supply"
    try:
        for name in os.listdir(base):
            cap_path = os.path.join(base, name, "capacity")
            if os.path.exists(cap_path):
                with open(cap_path) as f:
                    return int(f.read().strip()), None
    except Exception:
        pass
    return None, None

def find_backlight_path():
    base = "/sys/class/backlight"
    try:
        entries = os.listdir(base)
    except Exception:
        return None
    if not entries:
        return None
    return os.path.join(base, entries[0], "brightness")

def get_backlight_max(path):
    if not path:
        return None
    max_path = path.replace("brightness", "max_brightness")
    try:
        with open(max_path) as f:
            return int(f.read().strip())
    except Exception:
        return None

BACKLIGHT_PATH = find_backlight_path()
BACKLIGHT_MAX = get_backlight_max(BACKLIGHT_PATH)
_backlight_level = None

def set_backlight(pct):
    global _backlight_level
    if not BACKLIGHT_PATH or not BACKLIGHT_MAX or pct == _backlight_level:
        return
    _backlight_level = pct
    try:
        val = max(1, int(BACKLIGHT_MAX * pct))
        with open(BACKLIGHT_PATH, "w") as f:
            f.write(str(val))
    except Exception:
        pass

pygame.init()
pygame.mouse.set_visible(False)
screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
W, H = screen.get_size()
canvas = pygame.Surface((W, H))
clock = pygame.time.Clock()

DIM_OVERLAY = pygame.Surface((W, H), pygame.SRCALPHA)
DIM_OVERLAY.fill((0, 0, 0, 160))

font_hero = pygame.font.SysFont(None, 140, bold=True)
font_big = pygame.font.SysFont(None, 70, bold=True)
font_med = pygame.font.SysFont(None, 40)
font_small = pygame.font.SysFont(None, 26)
font_tiny = pygame.font.SysFont(None, 22)

TOUCH_CAL_PATH = os.path.expanduser("~/.sentinel-touch-cal.json")

def load_touch_cal():
    try:
        with open(TOUCH_CAL_PATH) as f:
            c = json.load(f)
        return [float(c[k]) for k in "abcdef"]
    except Exception:
        return None

touch_cal = load_touch_cal()

def raw_to_canvas(pos):
    if touch_cal:
        a, b, c, d, e, f = touch_cal
        x, y = pos
        return (int(round(a * x + b * y + c)), int(round(d * x + e * y + f)))
    # Uncalibrated: the screen is mounted rotated 180 degrees.
    return ((W - 1) - pos[0], (H - 1) - pos[1])

def draw_center_text(surface, text, font, color, cx, cy):
    img = font.render(str(text), True, color)
    surface.blit(img, (cx - img.get_width() // 2, cy - img.get_height() // 2))

def draw_left_text(surface, text, font, color, x, y):
    img = font.render(str(text), True, color)
    surface.blit(img, (x, y))

def draw_right_text(surface, text, font, color, right_x, y):
    img = font.render(str(text), True, color)
    surface.blit(img, (right_x - img.get_width(), y))

def draw_glow_text(surface, text, font, color, glow_color, cx, cy):
    glow = font.render(str(text), True, glow_color)
    for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
        surface.blit(glow, (cx - glow.get_width() // 2 + dx, cy - glow.get_height() // 2 + dy))
    main = font.render(str(text), True, color)
    surface.blit(main, (cx - main.get_width() // 2, cy - main.get_height() // 2))

def draw_corner_brackets(surface, color, arm=36, thickness=3, inset=10):
    w, h = surface.get_size()
    corners = [
        ((inset, inset), (1, 0), (0, 1)),
        ((w - inset, inset), (-1, 0), (0, 1)),
        ((inset, h - inset), (1, 0), (0, -1)),
        ((w - inset, h - inset), (-1, 0), (0, -1)),
    ]
    for (x, y), dx, dy in corners:
        pygame.draw.line(surface, color, (x, y), (x + dx[0] * arm, y + dx[1] * arm), thickness)
        pygame.draw.line(surface, color, (x, y), (x + dy[0] * arm, y + dy[1] * arm), thickness)

_radar_surf = None

def draw_radar(surface, cx, cy, radius, color, elapsed):
    global _radar_surf
    if _radar_surf is None or _radar_surf.get_width() != radius * 2:
        _radar_surf = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
    fx = _radar_surf
    fx.fill((0, 0, 0, 0))
    center = (radius, radius)
    for ring in (1.0, 0.66, 0.33):
        pygame.draw.circle(fx, (*color, 40), center, int(radius * ring), 1)
    pygame.draw.line(fx, (*color, 40), (0, radius), (radius * 2, radius), 1)
    pygame.draw.line(fx, (*color, 40), (radius, 0), (radius, radius * 2), 1)

    sweep_angle = (elapsed * 60) % 360
    trail = 50
    for i in range(trail):
        a = math.radians(sweep_angle - i)
        alpha = max(0, int(90 * (1 - i / trail)))
        ex = center[0] + radius * math.cos(a)
        ey = center[1] + radius * math.sin(a)
        pygame.draw.line(fx, (*color, alpha), center, (ex, ey), 2)

    surface.blit(fx, (cx - radius, cy - radius))

def pulse(elapsed, speed=2.2, lo=90, hi=255):
    t = (math.sin(elapsed * speed) + 1) / 2
    return int(lo + (hi - lo) * t)

def draw_battery_indicator(surface):
    batt = data.get("battery")
    if batt is None:
        # Unreadable battery also means PiSugar's safe shutdown can't work, so say so.
        if data.get("battery_checked"):
            draw_right_text(surface, "BATT ?", font_tiny, RED, W - 16, 14)
        return
    color = GREEN if batt > 50 else (ORANGE if batt > 20 else RED)
    charging = data.get("charging")
    text = f"{batt}%" + (" +" if charging else "")
    img = font_tiny.render(text, True, color)
    right_x = W - 16
    top_y = 14
    surface.blit(img, (right_x - img.get_width(), top_y))

    icon_w, icon_h = 22, 11
    icon_x = right_x - img.get_width() - 30
    icon_y = top_y + (img.get_height() - icon_h) // 2
    pygame.draw.rect(surface, color, (icon_x, icon_y, icon_w, icon_h), width=1, border_radius=2)
    pygame.draw.rect(surface, color, (icon_x + icon_w, icon_y + 3, 2, icon_h - 6))
    fill_w = max(0, int((icon_w - 4) * (batt / 100)))
    if fill_w > 0:
        pygame.draw.rect(surface, color, (icon_x + 2, icon_y + 2, fill_w, icon_h - 4))

def draw_scan_dot(surface, elapsed, x, y):
    scanning = data.get("scanning")
    if scanning is True:
        color, alpha = GREEN, pulse(elapsed)
    elif scanning is False:
        color, alpha = RED, 160
    else:
        color, alpha = (100, 100, 100), 160
    dot_surf = pygame.Surface((16, 16), pygame.SRCALPHA)
    pygame.draw.circle(dot_surf, (*color, alpha), (8, 8), 5)
    surface.blit(dot_surf, (x, y))

STATE_HOME = "home"
STATE_MENU = "menu"
STATE_DEVICES = "device_list"
STATE_TRACKER = "tracker"
STATE_DEVICE_DETAIL = "device_detail"
STATE_GPS = "gps_screen"
STATE_POWER = "power"
STATE_ALERTS = "alerts"
STATE_FOLLOWERS = "followers"
STATE_TOUCH_CAL = "touch_cal"
state = STATE_HOME

power_pending = None  # None, "shutdown", "restart"
power_pending_until = 0

IDLE_DIM_SEC = 120     # 2 min untouched -> dim
IDLE_SLEEP_SEC = 300   # 5 min untouched -> screen off (first tap only wakes)
last_touch_time = time.time()
screen_asleep = False

devices_list = []
current_page = 0
devices_last_poll = 0
devices_poll_interval = 3.0
ROW_H = 74
LIST_TOP = 76
LIST_BOTTOM = H - 148
rows_per_page = (LIST_BOTTOM - LIST_TOP) // ROW_H

sort_modes = ["signal", "name", "last_time"]
sort_mode_idx = 0

BTN_W = (W - 40) // 3
PREV_RECT = pygame.Rect(10, H - 64, BTN_W, 54)
BACK_RECT = pygame.Rect(20 + BTN_W, H - 64, BTN_W, 54)
NEXT_RECT = pygame.Rect(30 + 2 * BTN_W, H - 64, BTN_W, 54)
DETAILS_RECT = pygame.Rect(10, H - 128, W - 20, 46)

HOME_BTN_Y = 670
HOME_BTN_H = 55
HOME_BTN_W = (W - 50) // 2
HOME_SCAN_RECT = pygame.Rect(20, HOME_BTN_Y, HOME_BTN_W, HOME_BTN_H)
HOME_TRACK_RECT = pygame.Rect(30 + HOME_BTN_W, HOME_BTN_Y, HOME_BTN_W, HOME_BTN_H)

LONG_PRESS_SEC = 0.5
row_down_time = None
row_down_idx = None

last_poll = 0
poll_interval = 2.0
data = {"dev": "?", "wifi": 0, "bt": 0, "uptime": "?", "mem": "?", "gps": None, "error": None,
        "scanning": None, "source_uuids": {}, "battery": None, "charging": None}
start_time = time.time()

scan_request = None  # None, "open" or "close"; executed by the poll worker

def api_cmd(path):
    req = urllib.request.Request(BASE + path)
    req.add_header("Authorization", "Basic " + _auth)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            r.read()
        return True
    except Exception:
        return False

def get_sources():
    try:
        return api_get("/datasource/all_sources.json")
    except Exception:
        return None

def request_scan_toggle():
    global scan_request
    current = data.get("scanning")
    if current is None:
        return
    scan_request = "close" if current else "open"
    data["scanning"] = None

def set_scan(cmd):
    for uuid in data.get("source_uuids", {}).values():
        api_cmd(f"/datasource/by-uuid/{uuid}/{cmd}_source.cmd")

def poll_kismet():
    data["battery"], data["charging"] = get_battery_status()
    data["battery_checked"] = True

    status = get_status()
    if "_error" in status:
        data["error"] = status["_error"]
        return
    data["error"] = None
    data["dev"] = status.get("kismet.system.devices.count", "?")
    now = status.get("kismet.system.timestamp.sec", 0)
    start = status.get("kismet.system.timestamp.start_sec", now)
    data["uptime"] = fmt_uptime(now - start) if now and start else "?"
    mem = status.get("kismet.system.memory.rss", 0)
    data["mem"] = f"{mem/1024:.0f} MB" if mem else "?"

    wifi, bt = 0, 0
    phys = get_phys()
    if phys:
        for p in phys:
            name = p.get("kismet.phy.phy_name", "")
            count = p.get("kismet.phy.device_count", p.get("kismet.phy.devices", 0))
            if name == "IEEE802.11":
                wifi = count
            elif name == "Bluetooth":
                bt = count
    data["wifi"] = wifi
    data["bt"] = bt
    data["gps"] = get_gps()

    sources = get_sources()
    if sources:
        uuids = {}
        running_all = True
        for s in sources:
            name = s.get("kismet.datasource.name", "")
            uuid = s.get("kismet.datasource.uuid", "")
            running = s.get("kismet.datasource.running", 0)
            paused = s.get("kismet.datasource.paused", 0)
            uuids[name] = uuid
            if not running or paused:
                running_all = False
        data["source_uuids"] = uuids
        data["scanning"] = running_all
        data["sources"] = sources

def draw_home(elapsed):
    canvas.fill(BLACK)
    cx = W // 2

    draw_corner_brackets(canvas, CYAN)

    draw_center_text(canvas, "SENTINEL", font_med, ORANGE_HI, cx, 34)
    clock_str = time.strftime("%H:%M:%S")
    draw_center_text(canvas, clock_str, font_tiny, ORANGE, cx, 62)

    dot_color = RED if data["error"] else GREEN
    dot_alpha = pulse(elapsed)
    dot_surf = pygame.Surface((20, 20), pygame.SRCALPHA)
    pygame.draw.circle(dot_surf, (*dot_color, dot_alpha), (10, 10), 6)
    canvas.blit(dot_surf, (30, 24))

    radar_cx, radar_cy, radar_r = cx, 220, 190
    draw_radar(canvas, radar_cx, radar_cy, radar_r, ORANGE, elapsed)

    draw_glow_text(canvas, data["dev"], font_hero, ORANGE_HI, ORANGE_DIM, cx, 220)
    draw_center_text(canvas, "DEVICES", font_med, ORANGE, cx, 300)

    if alerts_unseen:
        word = "ALERT" if alerts_unseen == 1 else "ALERTS"
        badge = font_small.render(f"! {alerts_unseen} NEW {word}", True, RED)
        badge.set_alpha(pulse(elapsed, speed=4, lo=120))
        badge_rect = badge.get_rect(center=(cx, 352))
        pygame.draw.rect(canvas, BLACK, badge_rect.inflate(16, 8), border_radius=6)
        pygame.draw.rect(canvas, RED, badge_rect.inflate(16, 8), width=1, border_radius=6)
        canvas.blit(badge, badge_rect)

    draw_center_text(canvas, data["wifi"], font_big, ORANGE_HI, cx - 110, 430)
    draw_center_text(canvas, "Wi-Fi", font_small, ORANGE, cx - 110, 478)
    draw_center_text(canvas, data["bt"], font_big, ORANGE_HI, cx + 110, 430)
    draw_center_text(canvas, "Bluetooth", font_small, ORANGE, cx + 110, 478)

    draw_center_text(canvas, f"Uptime {data['uptime']}   Mem {data['mem']}", font_small, ORANGE, cx, 530)

    gps = data["gps"]
    gps_line = "No GPS data"
    if gps:
        fix = gps.get("kismet.common.location.fix", 0)
        if fix and fix >= 2:
            geo = gps.get("kismet.common.location.geopoint", [None, None])
            lon, lat = (geo[0], geo[1]) if geo and len(geo) >= 2 else (None, None)
            gps_line = f"Fix {'2D' if fix==2 else '3D'}  Lat {lat:.5f} Lon {lon:.5f}" if lat else f"Fix {fix}"
        else:
            gps_line = "Acquiring fix... (needs sky)"
    draw_center_text(canvas, gps_line, font_small, ORANGE, cx, 570)

    if data.get("battery_checked") and data.get("battery") is None:
        draw_center_text(canvas, "No battery reading: press PiSugar button", font_small, RED, cx, 612)

    scanning = data.get("scanning")
    if scanning is True:
        scan_label, scan_color = "STOP SCAN", GREEN
    elif scanning is False:
        scan_label, scan_color = "START SCAN", RED
    else:
        scan_label, scan_color = "SCAN: ?", ORANGE
    pygame.draw.rect(canvas, scan_color, HOME_SCAN_RECT, width=3, border_radius=10)
    draw_center_text(canvas, scan_label, font_small, scan_color, HOME_SCAN_RECT.centerx, HOME_SCAN_RECT.centery)

    if locked is not None:
        track_label = f"TRACK: {(locked['name'] or locked['mac'])[:10]}"
        track_color = RED
    else:
        track_label = "NO TARGET"
        track_color = (80, 80, 80)
    pygame.draw.rect(canvas, track_color, HOME_TRACK_RECT, width=3, border_radius=10)
    draw_center_text(canvas, track_label, font_small, track_color, HOME_TRACK_RECT.centerx, HOME_TRACK_RECT.centery)

    if int(elapsed * 1.5) % 2 == 0:
        draw_center_text(canvas, "TAP TO OPEN MENU", font_small, GREEN, cx, H - 40)

    if data["error"]:
        draw_center_text(canvas, f"Kismet error: {data['error']}", font_small, RED, cx, H // 2 + 260)

def sort_devices(lst):
    mode = sort_modes[sort_mode_idx]
    if mode == "signal":
        return sorted(lst, key=lambda d: d["signal"] or -999, reverse=True)
    if mode == "name":
        return sorted(lst, key=lambda d: (d["name"] or d["mac"]).lower())
    return sorted(lst, key=lambda d: d.get("last_time", 0), reverse=True)

def refresh_devices():
    global devices_list
    rows = get_devices()
    processed = []
    for d in rows:
        processed.append({
            "key": d.get("key", ""),
            "mac": d.get("mac", "?"),
            "name": d.get("name") or "",
            "phy": d.get("phy", "?"),
            "channel": d.get("channel", "") or "",
            "crypt": d.get("crypt", "") or "",
            "signal": d.get("signal", 0) or 0,
            "last_time": d.get("last_time", 0) or 0,
        })
    devices_list = sort_devices(processed)

def enter_devices_screen():
    global state, current_page, devices_last_poll
    current_page = 0
    devices_last_poll = 0
    state = STATE_DEVICES

def max_page():
    if not devices_list:
        return 0
    return max(0, (len(devices_list) - 1) // rows_per_page)

SORT_LABEL_RECT = None  # computed in draw_devices, used by hit test
flash_key = None
flash_until = 0
locked = None  # {"key","mac","name"} of the currently locked-on device, or None

def draw_devices():
    global SORT_LABEL_RECT
    canvas.fill(BLACK)
    draw_corner_brackets(canvas, CYAN)
    draw_scan_dot(canvas, time.time() - start_time, 20, 18)
    devs = devices_list
    title = f"DEVICES ({len(devs)})"
    draw_center_text(canvas, title, font_med, CYAN, W // 2, 30)

    sort_text = f"SORT: {sort_modes[sort_mode_idx].upper()}  (tap to change)"
    img = font_tiny.render(sort_text, True, ORANGE)
    rect = img.get_rect(center=(W // 2, 66))
    canvas.blit(img, rect)
    SORT_LABEL_RECT = rect.inflate(20, 24)

    start_idx = current_page * rows_per_page
    page_devices = devs[start_idx:start_idx + rows_per_page]
    y = LIST_TOP
    for dev in page_devices:
        flashing = dev["key"] == flash_key and time.time() < flash_until
        is_locked = locked is not None and dev["key"] == locked["key"]
        row_rect = pygame.Rect(10, y, W - 20, ROW_H - 6)
        if flashing:
            fill, border, bw = (40, 30, 0), GREEN, 3
        elif is_locked:
            fill, border, bw = (0, 40, 40), RED, 3
        else:
            fill, border, bw = (20, 20, 20), CYAN, 1
        pygame.draw.rect(canvas, fill, row_rect, border_radius=6)
        pygame.draw.rect(canvas, border, row_rect, width=bw, border_radius=6)
        label = dev["name"] if dev["name"] else dev["mac"]
        if is_locked:
            label = "◉ " + label
        draw_left_text(canvas, label[:22], font_small, RED if is_locked else CYAN, 20, y + 6)
        sub = f'{dev["phy"]}  ch{dev["channel"] or "?"}  {dev["crypt"] or "open"}'
        draw_left_text(canvas, sub[:34], font_tiny, ORANGE, 20, y + 34)
        sig = dev["signal"]
        sig_text = f"{sig} dBm" if sig else "n/a"
        sig_color = GREEN if sig and sig > -60 else (ORANGE if sig else (60, 60, 60))
        draw_right_text(canvas, sig_text, font_small, sig_color, W - 20, y + 6)
        y += ROW_H

    details_active = locked is not None
    details_color = CYAN if details_active else (70, 70, 70)
    pygame.draw.rect(canvas, details_color, DETAILS_RECT, width=3, border_radius=10)
    details_label = "DEVICE DETAILS" if details_active else "DETAILS (select a device)"
    draw_center_text(canvas, details_label, font_small, details_color, DETAILS_RECT.centerx, DETAILS_RECT.centery)

    for rect, label in ((PREV_RECT, "< PREV"), (BACK_RECT, "BACK"), (NEXT_RECT, "NEXT >")):
        active = not ((label == "< PREV" and current_page == 0) or (label == "NEXT >" and current_page >= max_page()))
        color = ORANGE if active or label == "BACK" else (60, 45, 0)
        pygame.draw.rect(canvas, color, rect, width=3, border_radius=10)
        draw_center_text(canvas, label, font_small, color, rect.centerx, rect.centery)

    draw_center_text(canvas, f"Page {current_page + 1} / {max_page() + 1}", font_tiny, ORANGE, W // 2, LIST_BOTTOM + 8)

def handle_devices_controls(pos):
    """Immediate (fire-on-DOWN) controls: sort label, details, back/prev/next. Returns True if handled."""
    global state, sort_mode_idx, current_page, devices_list
    if SORT_LABEL_RECT and SORT_LABEL_RECT.collidepoint(pos):
        sort_mode_idx = (sort_mode_idx + 1) % len(sort_modes)
        devices_list = sort_devices(devices_list)
        current_page = 0
        return True
    if DETAILS_RECT.collidepoint(pos):
        if locked is not None:
            enter_details_screen()
        else:
            print("No device locked -- tap a row first", flush=True)
        return True
    if BACK_RECT.collidepoint(pos):
        state = STATE_MENU
        return True
    if PREV_RECT.collidepoint(pos):
        current_page = max(0, current_page - 1)
        return True
    if NEXT_RECT.collidepoint(pos):
        current_page = min(max_page(), current_page + 1)
        return True
    return False

def row_index_at(pos):
    x, y = pos
    if y < LIST_TOP or y > LIST_BOTTOM:
        return None
    idx = current_page * rows_per_page + int((y - LIST_TOP) // ROW_H)
    if 0 <= idx < len(devices_list):
        return idx
    return None

def resolve_row_release(idx, duration):
    """A device row was released after `duration` seconds. Short tap = lock/unlock. Long-press = lock + jump to tracker."""
    global locked, flash_key, flash_until
    devs = devices_list
    if idx is None or idx >= len(devs):
        return
    dev = devs[idx]
    flash_key = dev["key"]
    flash_until = time.time() + 0.4
    if duration >= LONG_PRESS_SEC:
        locked = {"key": dev["key"], "mac": dev["mac"], "name": dev["name"]}
        print(f"Long-press: locked onto {dev['mac']} ({dev['name']}) -> tracker", flush=True)
        enter_tracker_screen()
    elif locked is not None and locked["key"] == dev["key"]:
        locked = None
        print(f"Unlocked {dev['mac']}", flush=True)
    else:
        locked = {"key": dev["key"], "mac": dev["mac"], "name": dev["name"]}
        print(f"Locked onto {dev['mac']} ({dev['name']})", flush=True)

tracker_signal = None
tracker_signal_smooth = None
tracker_last_seen = None
tracker_phy = None
tracker_channel = None
tracker_error = None
tracker_last_poll = 0
tracker_poll_interval = 0.5
SMOOTH_ALPHA = 0.35
FAR_DBM = -95
NEAR_DBM = -30
STALE_SEC = 45
tracker_mode = "pulse"  # "pulse" or "spectrum"
tracker_history = deque(maxlen=48)
TRACKER_MODE_RECT = pygame.Rect(10, 82, W - 20, 54)
TRACKER_MODE_HIT = pygame.Rect(0, 70, W, 130)

ECG_WINDOW = 12.0  # seconds of history across the screen
ECG_LEFT, ECG_RIGHT = 20, W - 20
ECG_TOP, ECG_BOTTOM = 250, H - 190
ECG_BASE = ECG_TOP + int((ECG_BOTTOM - ECG_TOP) * 0.7)
ECG_AMP = ECG_BASE - ECG_TOP - 10
# Phosphor-style fade: older parts of the trace (left side) are dimmed.
ECG_FADE = pygame.Surface((ECG_RIGHT - ECG_LEFT, ECG_BOTTOM - ECG_TOP + 1), pygame.SRCALPHA)
for _x in range(ECG_FADE.get_width()):
    _a = int(220 * (1 - _x / ECG_FADE.get_width()) ** 2)
    pygame.draw.line(ECG_FADE, (0, 0, 0, _a), (_x, 0), (_x, ECG_FADE.get_height()))

# While the Tracker is open on a Wi-Fi device, the sniffer is locked to that device's
# channel so its packets arrive continuously instead of once per hop cycle.
chan_lock = None  # {"uuid", "channel", "hop_channels"} while a lock is held

def set_channel_cmd(uuid, cmd):
    try:
        api_post(f"/datasource/by-uuid/{uuid}/set_channel.cmd", {"json": json.dumps(cmd)})
        return True
    except Exception as e:
        print(f"set_channel failed: {e!r}", flush=True)
        return False

def manage_channel_lock():
    """Runs in the poll worker: take or release the channel lock to match the current screen."""
    global chan_lock
    want = None
    if (state == STATE_TRACKER and locked is not None and data.get("scanning")
            and tracker_phy == "IEEE802.11" and tracker_channel):
        want = str(tracker_channel)
    if chan_lock and want != chan_lock["channel"]:
        set_channel_cmd(chan_lock["uuid"], {"cmd": "hop", "uuid": chan_lock["uuid"],
                                            "channels": chan_lock["hop_channels"]})
        chan_lock = None
    if want and chan_lock is None:
        for s in data.get("sources") or []:
            if s.get("kismet.datasource.hopping") and want in (s.get("kismet.datasource.channels") or []):
                uuid = s.get("kismet.datasource.uuid")
                if set_channel_cmd(uuid, {"cmd": "lock", "uuid": uuid, "channel": want}):
                    chan_lock = {"uuid": uuid, "channel": want,
                                 "hop_channels": s.get("kismet.datasource.hop_channels") or []}
                break

def get_device_by_key(key):
    try:
        return api_get(f"/devices/by-key/{key}/device.json")
    except Exception as e:
        return {"_error": str(e)}

def poll_tracker():
    global tracker_signal, tracker_signal_smooth, tracker_last_seen, tracker_error, tracker_phy, tracker_channel
    target = locked
    if target is None:
        return
    key = target["key"]
    d = get_device_by_key(key)
    # The user may have switched devices while the request was in flight.
    if locked is None or locked["key"] != key:
        return
    if not d or "_error" in d:
        tracker_error = (d or {}).get("_error", "device not found")
        return
    tracker_error = None
    tracker_phy = d.get("kismet.device.base.phyname")
    tracker_channel = d.get("kismet.device.base.channel")
    prev_seen, prev_sig = tracker_last_seen, tracker_signal
    sig = d.get("kismet.device.base.signal", {})
    tracker_signal = sig.get("kismet.common.signal.last_signal")
    tracker_last_seen = d.get("kismet.device.base.last_time")
    if tracker_signal is not None:
        if tracker_signal_smooth is None:
            tracker_signal_smooth = tracker_signal
        else:
            tracker_signal_smooth = tracker_signal_smooth * (1 - SMOOTH_ALPHA) + tracker_signal * SMOOTH_ALPHA
    # A beat on the spectrum trace = Kismet heard a new packet since the last poll.
    # Real readings are negative dBm; 0 is Kismet's "no reading" placeholder.
    heard = bool(tracker_signal) and tracker_signal < 0 and (
        tracker_last_seen != prev_seen or tracker_signal != prev_sig)
    tracker_history.append((time.time(), tracker_signal, heard))

def enter_tracker_screen():
    global state, tracker_last_poll, tracker_signal, tracker_signal_smooth, tracker_last_seen, tracker_error
    global tracker_phy, tracker_channel
    tracker_signal = None
    tracker_signal_smooth = None
    tracker_last_seen = None
    tracker_phy = None
    tracker_channel = None
    tracker_error = None
    tracker_history.clear()
    tracker_last_poll = 0
    state = STATE_TRACKER

def closeness(signal):
    if signal is None:
        return 0.0
    c = (signal - FAR_DBM) / (NEAR_DBM - FAR_DBM)
    return max(0.0, min(1.0, c))

def gradient_color(c):
    stops = [(0.0, CYAN), (0.33, GREEN), (0.66, ORANGE), (1.0, RED)]
    for i in range(len(stops) - 1):
        c0, col0 = stops[i]
        c1, col1 = stops[i + 1]
        if c0 <= c <= c1:
            t = (c - c0) / (c1 - c0) if c1 > c0 else 0
            return tuple(int(col0[j] + (col1[j] - col0[j]) * t) for j in range(3))
    return stops[-1][1]

def draw_tracker(elapsed):
    canvas.fill(BLACK)
    if locked is None:
        draw_center_text(canvas, "No device locked", font_med, RED, W // 2, H // 2)
        draw_center_text(canvas, "TAP TO GO BACK", font_small, ORANGE, W // 2, H - 40)
        return

    display_signal = tracker_signal_smooth if tracker_signal_smooth is not None else tracker_signal
    c = closeness(display_signal)
    color = gradient_color(c)
    draw_corner_brackets(canvas, color)
    draw_scan_dot(canvas, elapsed, 20, 18)

    name = locked["name"] or locked["mac"]
    draw_center_text(canvas, name[:24], font_small, color, W // 2, 30)
    draw_center_text(canvas, locked["mac"], font_tiny, ORANGE, W // 2, 56)

    pygame.draw.rect(canvas, CYAN, TRACKER_MODE_RECT, width=2, border_radius=8)
    draw_center_text(canvas, f"MODE: {tracker_mode.upper()} (tap to switch)", font_tiny, CYAN, TRACKER_MODE_RECT.centerx, TRACKER_MODE_RECT.centery)
    lock = chan_lock
    if lock:
        draw_center_text(canvas, f"ALFA locked to ch {lock['channel']}", font_tiny, CYAN, W // 2, 152)

    stale = tracker_last_seen is not None and (time.time() - tracker_last_seen > STALE_SEC)
    cx, cy = W // 2, H // 2 - 30

    if display_signal is None or tracker_error:
        pygame.draw.circle(canvas, (60, 60, 60), (cx, cy), 100, 3)
        msg = "LOST" if tracker_error else "NO SIGNAL YET"
        draw_center_text(canvas, msg, font_med, (120, 120, 120), cx, cy)
    else:
        pulse_color = color if not stale else tuple(v // 2 for v in color)
        rate = 0.6 + c * 5.4  # ~0.083 Hz per dB across the FAR..NEAR range
        pulse_t = (math.sin(elapsed * rate * 2 * math.pi) + 1) / 2
        base_r = 70
        r = int(base_r + pulse_t * 40 * (0.3 + c))
        for i, mult in enumerate((1.0, 0.7, 0.45)):
            alpha = int(70 * (1 - i * 0.25))
            fx = pygame.Surface((r * 2 + 20, r * 2 + 20), pygame.SRCALPHA)
            pygame.draw.circle(fx, (*pulse_color, alpha), (r + 10, r + 10), int(r * mult))
            canvas.blit(fx, (cx - r - 10, cy - r - 10))
        pygame.draw.circle(canvas, pulse_color, (cx, cy), r, 4)
        draw_center_text(canvas, f"{display_signal:.0f} dBm", font_big, pulse_color, cx, cy)
        if stale:
            draw_center_text(canvas, "waiting for next channel pass...", font_tiny, (150, 150, 150), cx, cy + 68)

    bar_w = W - 60
    bar_x = 30
    bar_y = H - 150
    pygame.draw.rect(canvas, (40, 40, 40), (bar_x, bar_y, bar_w, 24), border_radius=6)
    fill_w = int(bar_w * c)
    if fill_w > 0:
        pygame.draw.rect(canvas, color, (bar_x, bar_y, fill_w, 24), border_radius=6)
    draw_left_text(canvas, "FAR", font_tiny, ORANGE, bar_x, bar_y + 30)
    draw_right_text(canvas, "CLOSE", font_tiny, ORANGE, bar_x + bar_w, bar_y + 30)

    if tracker_error:
        draw_center_text(canvas, tracker_error[:40], font_tiny, RED, W // 2, H - 60)

    draw_center_text(canvas, "TAP ANYWHERE FOR BACK", font_tiny, ORANGE, W // 2, H - 30)

def draw_tracker_spectrum(elapsed):
    canvas.fill(BLACK)
    if locked is None:
        draw_center_text(canvas, "No device locked", font_med, RED, W // 2, H // 2)
        draw_center_text(canvas, "TAP TO GO BACK", font_small, ORANGE, W // 2, H - 40)
        return

    display_signal = tracker_signal_smooth if tracker_signal_smooth is not None else tracker_signal
    c = closeness(display_signal)
    color = gradient_color(c)
    draw_corner_brackets(canvas, color)
    draw_scan_dot(canvas, elapsed, 20, 18)

    name = locked["name"] or locked["mac"]
    draw_center_text(canvas, name[:24], font_small, color, W // 2, 30)
    draw_center_text(canvas, locked["mac"], font_tiny, ORANGE, W // 2, 56)

    pygame.draw.rect(canvas, CYAN, TRACKER_MODE_RECT, width=2, border_radius=8)
    draw_center_text(canvas, f"MODE: {tracker_mode.upper()} (tap to switch)", font_tiny, CYAN, TRACKER_MODE_RECT.centerx, TRACKER_MODE_RECT.centery)
    lock = chan_lock
    if lock:
        draw_center_text(canvas, f"ALFA locked to ch {lock['channel']}", font_tiny, CYAN, W // 2, 152)

    if tracker_error:
        draw_center_text(canvas, tracker_error[:40], font_tiny, RED, W // 2, 200)
    elif display_signal is not None:
        draw_center_text(canvas, f"{display_signal:.0f} dBm", font_big, color, W // 2, 200)
    else:
        draw_center_text(canvas, "NO SIGNAL YET", font_med, (120, 120, 120), W // 2, 200)

    def ecg_y(dbm):
        return ECG_BASE - int(closeness(dbm) * ECG_AMP)

    # ECG-paper grid, then the flat baseline the beats rise from.
    for gx in range(ECG_LEFT + 40, ECG_RIGHT, 40):
        pygame.draw.line(canvas, (22, 22, 22), (gx, ECG_TOP), (gx, ECG_BOTTOM), 1)
    for dbm in (-40, -60, -80):
        pygame.draw.line(canvas, (32, 32, 32), (ECG_LEFT, ecg_y(dbm)), (ECG_RIGHT, ecg_y(dbm)), 1)
    pygame.draw.line(canvas, (0, 130, 60), (ECG_LEFT, ECG_BASE), (ECG_RIGHT, ECG_BASE), 2)

    # Snapshot: the poll worker appends to the deque from another thread.
    history = list(tracker_history)
    now = time.time()
    px_per_sec = (ECG_RIGHT - ECG_LEFT) / ECG_WINDOW
    last_beat = None
    for t, dbm, heard in history:
        if not dbm or dbm >= 0:
            continue
        if heard:
            last_beat = t
        x = int(ECG_RIGHT - (now - t) * px_per_sec)
        if x - 7 < ECG_LEFT:
            continue
        peak = ecg_y(dbm)
        amp = ECG_BASE - peak
        # QRS-style beat: small dip, sharp spike to the reading, deeper dip, back to baseline.
        pts = [(x - 7, ECG_BASE), (x - 4, ECG_BASE + int(amp * 0.08)), (x - 1, peak),
               (x + 2, ECG_BASE + int(amp * 0.25)), (x + 5, ECG_BASE)]
        if heard:
            bcolor = gradient_color(closeness(dbm))
            pygame.draw.lines(canvas, tuple(v // 3 for v in bcolor), False, pts, 6)
            pygame.draw.lines(canvas, bcolor, False, pts, 2)
        else:
            # No new packet since the last poll: a dim beat at the last known reading.
            pygame.draw.lines(canvas, (70, 70, 70), False, pts, 2)

    canvas.blit(ECG_FADE, (ECG_LEFT, ECG_TOP))
    for dbm in (-40, -60, -80):
        draw_left_text(canvas, str(dbm), font_tiny, (110, 110, 110), ECG_LEFT + 2, ecg_y(dbm) - 16)

    # Write head: flashes bright when a packet was just heard.
    fresh = last_beat is not None and now - last_beat < 0.4
    pygame.draw.circle(canvas, (210, 255, 225) if fresh else (0, 160, 80), (ECG_RIGHT, ECG_BASE), 6 if fresh else 4)

    stale = tracker_last_seen is not None and (time.time() - tracker_last_seen > STALE_SEC)
    if stale and display_signal is not None:
        draw_center_text(canvas, "waiting for next channel pass...", font_tiny, (150, 150, 150), W // 2, ECG_BOTTOM + 22)
    else:
        draw_center_text(canvas, "bright = new packet, gray = no new packet yet", font_tiny, (110, 110, 110), W // 2, ECG_BOTTOM + 22)

    draw_center_text(canvas, "TAP LOWER SCREEN FOR BACK", font_tiny, ORANGE, W // 2, H - 30)

detail_data = {}
detail_error = None
detail_last_poll = 0
detail_poll_interval = 2.0

def enter_details_screen():
    global state, detail_last_poll, detail_data, detail_error
    detail_data = {}
    detail_error = None
    detail_last_poll = 0
    state = STATE_DEVICE_DETAIL

def refresh_details():
    global detail_data, detail_error
    target = locked
    if target is None:
        return
    key = target["key"]
    d = get_device_by_key(key)
    if locked is None or locked["key"] != key:
        return
    if not d or "_error" in d:
        detail_error = (d or {}).get("_error", "device not found")
        detail_data = {}
        return
    detail_error = None
    detail_data = d

def fmt_epoch(ts):
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))
    except Exception:
        return "?"

def draw_device_detail():
    canvas.fill(BLACK)
    draw_corner_brackets(canvas, CYAN)
    draw_scan_dot(canvas, time.time() - start_time, 20, 18)

    if locked is None:
        draw_center_text(canvas, "No device locked", font_med, RED, W // 2, H // 2)
        draw_center_text(canvas, "TAP ANYWHERE FOR BACK", font_small, ORANGE, W // 2, H - 40)
        return

    name = locked["name"] or locked["mac"]
    draw_center_text(canvas, name[:24], font_small, CYAN, W // 2, 30)
    draw_center_text(canvas, locked["mac"], font_tiny, ORANGE, W // 2, 56)

    if detail_error:
        draw_center_text(canvas, detail_error[:40], font_small, RED, W // 2, H // 2)
        draw_center_text(canvas, "TAP ANYWHERE FOR BACK", font_small, ORANGE, W // 2, H - 40)
        return

    d = detail_data
    if not d:
        draw_center_text(canvas, "LOADING...", font_med, CYAN, W // 2, H // 2)
        draw_center_text(canvas, "TAP ANYWHERE FOR BACK", font_tiny, ORANGE, W // 2, H - 20)
        return

    sig = d.get("kismet.device.base.signal", {}) or {}
    loc = d.get("kismet.device.base.location", {}) or {}
    loc_last = loc.get("kismet.common.location.last", {}) or {}
    geo = loc_last.get("kismet.common.location.geopoint")
    packets = d.get("kismet.device.base.packets", {}) or {}

    first_seen = d.get("kismet.device.base.first_time")
    last_seen = d.get("kismet.device.base.last_time")

    rows = [
        ("Manufacturer", d.get("kismet.device.base.manuf") or "?"),
        ("Type", d.get("kismet.device.base.type") or "?"),
        ("Phy", d.get("kismet.device.base.phyname") or "?"),
        ("Channel", d.get("kismet.device.base.channel") or "?"),
        ("Frequency", f'{d.get("kismet.device.base.frequency")} Hz' if d.get("kismet.device.base.frequency") else "?"),
        ("Encryption", d.get("kismet.device.base.crypt") or "open"),
        ("Signal now", f'{sig.get("kismet.common.signal.last_signal", "?")} dBm'),
        ("Signal min", f'{sig.get("kismet.common.signal.min_signal", "?")} dBm'),
        ("Signal max", f'{sig.get("kismet.common.signal.max_signal", "?")} dBm'),
        ("Packets", packets.get("kismet.device.base.packets.total", "?")),
        ("Data size", d.get("kismet.device.base.datasize") or "?"),
        ("First seen", fmt_epoch(first_seen) if first_seen else "?"),
        ("Last seen", fmt_epoch(last_seen) if last_seen else "?"),
    ]
    if geo and len(geo) >= 2:
        rows.append(("GPS", f"{geo[1]:.5f}, {geo[0]:.5f}"))

    y = 90
    row_h = 42
    for label, value in rows:
        draw_left_text(canvas, label, font_tiny, ORANGE, 20, y)
        draw_right_text(canvas, str(value)[:22], font_tiny, CYAN, W - 20, y)
        y += row_h

    draw_center_text(canvas, "TAP ANYWHERE FOR BACK", font_tiny, ORANGE, W // 2, H - 20)

def draw_gps(elapsed):
    canvas.fill(BLACK)
    draw_corner_brackets(canvas, GREEN)
    draw_scan_dot(canvas, elapsed, 20, 18)
    draw_center_text(canvas, "GPS", font_med, GREEN, W // 2, 30)

    gps = data.get("gps")
    if not gps:
        draw_center_text(canvas, "No GPS data", font_med, RED, W // 2, H // 2)
        draw_center_text(canvas, "TAP ANYWHERE FOR BACK", font_tiny, ORANGE, W // 2, H - 30)
        return

    fix = gps.get("kismet.common.location.fix", 0)
    fix_label = {0: "NO FIX", 2: "2D FIX", 3: "3D FIX"}.get(fix, f"FIX {fix}")
    fix_color = GREEN if fix and fix >= 2 else RED
    draw_center_text(canvas, fix_label, font_big, fix_color, W // 2, 100)

    geo = gps.get("kismet.common.location.geopoint")
    lat, lon = (geo[1], geo[0]) if geo and len(geo) >= 2 else (None, None)
    alt = gps.get("kismet.common.location.alt")

    rows = [
        ("Latitude", f"{lat:.6f}" if lat is not None else "?"),
        ("Longitude", f"{lon:.6f}" if lon is not None else "?"),
        ("Altitude", f"{alt:.1f} m" if alt is not None else "?"),
    ]

    known_keys = {"kismet.common.location.fix", "kismet.common.location.geopoint", "kismet.common.location.alt"}
    for k, v in gps.items():
        if k in known_keys:
            continue
        label = k.replace("kismet.common.location.", "").replace("_", " ").title()
        rows.append((label, str(v)[:20]))

    y = 180
    row_h = 42
    for label, value in rows:
        draw_left_text(canvas, label, font_small, ORANGE, 24, y)
        draw_right_text(canvas, value, font_small, GREEN, W - 24, y)
        y += row_h
        if y > H - 110:
            break

    draw_center_text(canvas, "LIVE - updates every few seconds", font_tiny, ORANGE, W // 2, H - 56)
    draw_center_text(canvas, "TAP ANYWHERE FOR BACK", font_tiny, ORANGE, W // 2, H - 28)

# --- Alerts -------------------------------------------------------------------
# Kismet's own IDS alerts (deauth floods, spoofed APs, ...). Field names and the
# wrapped last-time endpoint were confirmed against /usr/share/kismet/httpd/js.
ALERTS_MAX = 200
ALERT_ROW_H = 96
ALERT_LIST_BOTTOM = H - 80
alerts_per_page = (ALERT_LIST_BOTTOM - LIST_TOP) // ALERT_ROW_H
alerts_list = []        # newest first; replaced by rebinding, never mutated in place
alerts_hashes = set()
alerts_since = 0        # Kismet's timestamp from the previous poll
alerts_unseen = 0       # non-system alerts that arrived while not on the Alerts screen
alerts_page = 0
alerts_last_poll = 0
alerts_poll_interval = 3.0
NO_MAC = "00:00:00:00:00:00"

def poll_alerts():
    global alerts_list, alerts_since, alerts_unseen
    resp = api_get(f"/alerts/wrapped/last-time/{alerts_since}/alerts.json")
    new = []
    for a in resp.get("kismet.alert.list", []):
        h = a.get("kismet.alert.hash")
        if h in alerts_hashes:
            continue
        alerts_hashes.add(h)
        mac = a.get("kismet.alert.transmitter_mac") or a.get("kismet.alert.source_mac") or ""
        new.append({
            "header": a.get("kismet.alert.header", "?"),
            "system": a.get("kismet.alert.class", "") == "SYSTEM",
            "severity": a.get("kismet.alert.severity", 0) or 0,
            "text": a.get("kismet.alert.text", ""),
            "time": a.get("kismet.alert.timestamp", 0) or 0,
            "mac": "" if mac == NO_MAC else mac,
        })
    alerts_since = resp.get("kismet.alert.timestamp", alerts_since)
    if not new:
        return
    new.sort(key=lambda a: a["time"], reverse=True)
    alerts_list = (new + alerts_list)[:ALERTS_MAX]
    if state != STATE_ALERTS:
        alerts_unseen += sum(1 for a in new if not a["system"])

def alert_color(a):
    # Kismet severities: 0 info, 5 low, 10 medium, 15 high, 20 critical
    if a["system"] or a["severity"] <= 0:
        return (130, 130, 130)
    return RED if a["severity"] >= 10 else ORANGE

def fit_text(text, font, max_w):
    if font.size(text)[0] <= max_w:
        return text
    while text and font.size(text + "...")[0] > max_w:
        text = text[:-1]
    return text + "..."

def fmt_alert_time(ts):
    if not ts:
        return "?"
    lt = time.localtime(ts)
    fmt = "%H:%M:%S" if time.strftime("%Y%m%d", lt) == time.strftime("%Y%m%d") else "%m-%d %H:%M"
    return time.strftime(fmt, lt)

def alerts_max_page():
    return max(0, (len(alerts_list) - 1) // alerts_per_page) if alerts_list else 0

def enter_alerts_screen():
    global state, alerts_page, alerts_unseen
    alerts_page = 0
    alerts_unseen = 0
    state = STATE_ALERTS

def draw_alerts():
    canvas.fill(BLACK)
    draw_corner_brackets(canvas, RED)
    draw_scan_dot(canvas, time.time() - start_time, 20, 18)
    lst = alerts_list
    draw_center_text(canvas, f"ALERTS ({len(lst)})", font_med, RED, W // 2, 30)
    if not lst:
        draw_center_text(canvas, "No alerts yet", font_med, GREEN, W // 2, H // 2 - 20)
        draw_center_text(canvas, "Kismet flags deauth floods, spoofed APs", font_tiny, ORANGE, W // 2, H // 2 + 20)
        draw_center_text(canvas, "and other suspicious activity here", font_tiny, ORANGE, W // 2, H // 2 + 44)
    page = lst[alerts_page * alerts_per_page:(alerts_page + 1) * alerts_per_page]
    y = LIST_TOP
    for a in page:
        color = alert_color(a)
        row_rect = pygame.Rect(10, y, W - 20, ALERT_ROW_H - 6)
        pygame.draw.rect(canvas, (20, 20, 20), row_rect, border_radius=6)
        pygame.draw.rect(canvas, color, row_rect, width=1 if a["system"] else 2, border_radius=6)
        when = fmt_alert_time(a["time"])
        time_w = font_tiny.size(when)[0]
        draw_left_text(canvas, fit_text(a["header"], font_small, W - 70 - time_w), font_small, color, 20, y + 6)
        draw_right_text(canvas, when, font_tiny, ORANGE, W - 20, y + 9)
        if a["mac"]:
            draw_left_text(canvas, a["mac"], font_tiny, CYAN, 20, y + 34)
        draw_left_text(canvas, fit_text(a["text"], font_tiny, W - 40), font_tiny, (200, 200, 200), 20, y + 58)
        y += ALERT_ROW_H

    for rect, label in ((PREV_RECT, "< PREV"), (BACK_RECT, "BACK"), (NEXT_RECT, "NEXT >")):
        active = not ((label == "< PREV" and alerts_page == 0) or (label == "NEXT >" and alerts_page >= alerts_max_page()))
        color = ORANGE if active or label == "BACK" else (60, 45, 0)
        pygame.draw.rect(canvas, color, rect, width=3, border_radius=10)
        draw_center_text(canvas, label, font_small, color, rect.centerx, rect.centery)
    if lst:
        draw_center_text(canvas, f"Page {alerts_page + 1} / {alerts_max_page() + 1}", font_tiny, ORANGE, W // 2, ALERT_LIST_BOTTOM - 4)

def handle_alerts_tap(pos):
    global state, alerts_page
    if BACK_RECT.collidepoint(pos):
        state = STATE_MENU
    elif PREV_RECT.collidepoint(pos):
        alerts_page = max(0, alerts_page - 1)
    elif NEXT_RECT.collidepoint(pos):
        alerts_page = min(alerts_max_page(), alerts_page + 1)

# --- Follower detection ------------------------------------------------------
# Flags any device (Bluetooth or Wi-Fi) heard at several places far apart while we
# move. Kismet's hci0 source records no advertisement data, so this can't say what
# kind of tracker something is -- only whether it keeps turning up along our route.
# Sightings use our own GPS fix at the moment a device is heard, and stay in memory.
FOLLOW_MIN_SEP_M = 300      # a new "place" must be this far from every earlier one
FOLLOW_MIN_PLACES = 3
FOLLOW_MIN_SPAN_SEC = 600   # and the sightings must span at least this long
FOLLOW_MAX_TRACKED = 3000
FOLLOW_ROW_H = 74
FOLLOW_LIST_BOTTOM = H - 100
follow_per_page = (FOLLOW_LIST_BOTTOM - LIST_TOP) // FOLLOW_ROW_H
FOLLOW_FIELDS = [
    ["kismet.device.base.key", "key"],
    ["kismet.device.base.macaddr", "mac"],
    ["kismet.device.base.commonname", "name"],
    ["kismet.device.base.phyname", "phy"],
    ["kismet.device.base.last_time", "last_time"],
]
follow_db = {}          # key -> {"mac","name","phy","places","first","last","flagged"}; poll thread only
follow_rows = []        # display snapshot, rebound each poll
follow_status = "Waiting for first poll"
follow_cutoff = 0
follow_last_poll = 0
follow_poll_interval = 10.0
follow_page = 0

# Indoor test mode: while ~/.sentinel-sim-walk exists, pretend we walk north at 5 m/s
# from a made-up point, so devices sitting at home look like they follow us.
SIM_WALK = os.path.exists(os.path.expanduser("~/.sentinel-sim-walk"))
if SIM_WALK:
    FOLLOW_MIN_SPAN_SEC = 60
sim_start = time.time()

# Devices the user marked as their own, kept in the encrypted vault (it holds MACs).
MINE_PATH = os.path.join(CAPTURE_VAULT, "sentinel", "mine.json")
follow_mine = set()
mine_loaded = False

def load_mine():
    global follow_mine, mine_loaded
    if mine_loaded or not os.path.ismount(CAPTURE_VAULT):
        return
    try:
        with open(MINE_PATH) as f:
            follow_mine = follow_mine | set(json.load(f))
    except FileNotFoundError:
        pass
    except Exception as e:
        print(f"mine list unreadable: {e!r}", flush=True)
    mine_loaded = True

def save_mine():
    if not os.path.ismount(CAPTURE_VAULT):
        print("vault locked -- 'mine' list kept in memory only", flush=True)
        return
    try:
        os.makedirs(os.path.dirname(MINE_PATH), exist_ok=True)
        tmp = MINE_PATH + ".tmp"
        with open(tmp, "w") as f:
            json.dump(sorted(follow_mine), f)
        os.replace(tmp, MINE_PATH)
    except Exception as e:
        print(f"could not save mine list: {e!r}", flush=True)

def current_fix():
    """(lat, lon) of where we are now, or None without a 2D/3D fix."""
    if SIM_WALK:
        meters = (time.time() - sim_start) * 5
        return 41.0 + meters / 111320, -90.0
    gps = data.get("gps")
    if not gps or (gps.get("kismet.common.location.fix") or 0) < 2:
        return None
    geo = gps.get("kismet.common.location.geopoint")
    if not geo or len(geo) < 2 or not geo[1]:
        return None
    return geo[1], geo[0]

def distance_m(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))

def raise_follower_alert(e):
    global alerts_list, alerts_unseen
    mins = int((e["last"] - e["first"]) // 60)
    label = e["name"] or e["mac"]
    alerts_list = ([{
        "header": "FOLLOWER",
        "system": False,
        "severity": 15,
        "text": f"{label} ({e['phy']}) seen at {len(e['places'])} places over {mins} min",
        "time": e["last"],
        "mac": e["mac"],
    }] + alerts_list)[:ALERTS_MAX]
    if state != STATE_ALERTS:
        alerts_unseen += 1

def poll_followers():
    global follow_cutoff, follow_rows, follow_status
    load_mine()
    prefix = "SIM WALK  " if SIM_WALK else ""
    pos = current_fix()
    if pos is None:
        follow_status = "Paused: needs a GPS fix"
        follow_cutoff = 0
        return
    now = time.time()
    cutoff = follow_cutoff or now - follow_poll_interval
    resp = api_post("/devices/views/all/devices.json",
                    {"json": json.dumps({"fields": FOLLOW_FIELDS}), "page": 0, "length": 1000})
    follow_cutoff = now
    rows = resp.get("data", []) if isinstance(resp, dict) else resp
    for d in rows:
        if (d.get("last_time") or 0) < cutoff - 2:
            continue
        key = d.get("key")
        e = follow_db.get(key)
        if e is None:
            e = follow_db[key] = {"places": [], "first": now, "flagged": False}
        e.update(mac=d.get("mac", "?"), name=d.get("name") or "", phy=d.get("phy", "?"), last=now)
        if len(e["places"]) < 20 and all(distance_m(pos, p) >= FOLLOW_MIN_SEP_M for p in e["places"]):
            e["places"].append(pos)
        if (not e["flagged"] and e["mac"] not in follow_mine
                and len(e["places"]) >= FOLLOW_MIN_PLACES and e["last"] - e["first"] >= FOLLOW_MIN_SPAN_SEC):
            e["flagged"] = True
            raise_follower_alert(e)
    if len(follow_db) > FOLLOW_MAX_TRACKED:
        for key, _ in sorted(follow_db.items(), key=lambda kv: kv[1]["last"])[:len(follow_db) - FOLLOW_MAX_TRACKED]:
            del follow_db[key]
    rows_out = [dict(e, key=k) for k, e in follow_db.items() if len(e["places"]) >= 2]
    rows_out.sort(key=lambda e: (e["mac"] in follow_mine, not e["flagged"], -len(e["places"]), -e["last"]))
    follow_rows = rows_out
    follow_status = f"{prefix}Watching {len(follow_db)} devices"

def followers_flagged():
    return sum(1 for e in follow_rows if e["flagged"] and e["mac"] not in follow_mine)

def follow_max_page():
    return max(0, (len(follow_rows) - 1) // follow_per_page) if follow_rows else 0

def enter_followers_screen():
    global state, follow_page
    follow_page = 0
    state = STATE_FOLLOWERS

def draw_followers():
    canvas.fill(BLACK)
    draw_corner_brackets(canvas, RED)
    draw_scan_dot(canvas, time.time() - start_time, 20, 18)
    draw_center_text(canvas, "FOLLOWERS", font_med, RED, W // 2, 30)
    status = follow_status
    draw_center_text(canvas, status, font_tiny, RED if SIM_WALK or status.startswith("Paused") else GREEN, W // 2, 62)
    rows = follow_rows
    if not rows:
        draw_center_text(canvas, "Nothing following you", font_med, GREEN, W // 2, H // 2 - 30)
        draw_center_text(canvas, f"Flags a device seen at {FOLLOW_MIN_PLACES}+ places", font_tiny, ORANGE, W // 2, H // 2 + 10)
        draw_center_text(canvas, f"{FOLLOW_MIN_SEP_M} m apart over {FOLLOW_MIN_SPAN_SEC // 60}+ min while you move", font_tiny, ORANGE, W // 2, H // 2 + 34)
    y = LIST_TOP
    for e in rows[follow_page * follow_per_page:(follow_page + 1) * follow_per_page]:
        mine = e["mac"] in follow_mine
        is_locked = locked is not None and locked["key"] == e["key"]
        if mine:
            color, verdict = (110, 110, 110), "mine"
        elif e["flagged"]:
            color, verdict = RED, "FOLLOWING YOU"
        else:
            color, verdict = ORANGE, "watching"
        row_rect = pygame.Rect(10, y, W - 20, FOLLOW_ROW_H - 6)
        pygame.draw.rect(canvas, (0, 40, 40) if is_locked else (20, 20, 20), row_rect, border_radius=6)
        pygame.draw.rect(canvas, CYAN if is_locked else color, row_rect, width=3 if is_locked else 1 + (e["flagged"] and not mine), border_radius=6)
        label = ("◉ " if is_locked else "") + (e["name"] or e["mac"])
        places = f"{len(e['places'])} places"
        draw_left_text(canvas, fit_text(label, font_small, W - 70 - font_small.size(places)[0]), font_small, color, 20, y + 6)
        draw_right_text(canvas, places, font_small, color, W - 20, y + 6)
        mins = int((e["last"] - e["first"]) // 60)
        draw_left_text(canvas, fit_text(f"{e['phy']}  {mins} min  {verdict}", font_tiny, W - 40), font_tiny, color, 20, y + 36)
        y += FOLLOW_ROW_H
    draw_center_text(canvas, "tap: lock for tracker   hold: mark as mine", font_tiny, ORANGE, W // 2, FOLLOW_LIST_BOTTOM + 14)
    for rect, label in ((PREV_RECT, "< PREV"), (BACK_RECT, "BACK"), (NEXT_RECT, "NEXT >")):
        active = not ((label == "< PREV" and follow_page == 0) or (label == "NEXT >" and follow_page >= follow_max_page()))
        color = ORANGE if active or label == "BACK" else (60, 45, 0)
        pygame.draw.rect(canvas, color, rect, width=3, border_radius=10)
        draw_center_text(canvas, label, font_small, color, rect.centerx, rect.centery)

def handle_followers_controls(pos):
    """Footer buttons fire on DOWN. Returns True if handled."""
    global state, follow_page
    if BACK_RECT.collidepoint(pos):
        state = STATE_MENU
    elif PREV_RECT.collidepoint(pos):
        follow_page = max(0, follow_page - 1)
    elif NEXT_RECT.collidepoint(pos):
        follow_page = min(follow_max_page(), follow_page + 1)
    else:
        return False
    return True

def follow_row_at(pos):
    if pos[1] < LIST_TOP or pos[1] >= LIST_TOP + follow_per_page * FOLLOW_ROW_H:
        return None
    idx = follow_page * follow_per_page + int((pos[1] - LIST_TOP) // FOLLOW_ROW_H)
    return idx if idx < len(follow_rows) else None

def resolve_follow_release(idx, duration):
    """Short tap = lock/unlock for the tracker. Long-press = toggle 'mine'."""
    global locked, follow_mine
    rows = follow_rows
    if idx is None or idx >= len(rows):
        return
    e = rows[idx]
    if duration >= LONG_PRESS_SEC:
        follow_mine = follow_mine - {e["mac"]} if e["mac"] in follow_mine else follow_mine | {e["mac"]}
        save_mine()
    elif locked is not None and locked["key"] == e["key"]:
        locked = None
    else:
        locked = {"key": e["key"], "mac": e["mac"], "name": e["name"]}

def get_menu_buttons():
    scanning = data.get("scanning")
    if scanning is True:
        scan_label, scan_color = "Stop Scan", GREEN
    elif scanning is False:
        scan_label, scan_color = "Start Scan", RED
    else:
        scan_label, scan_color = "Scan: ?", ORANGE
    if locked is not None:
        target = locked["name"] or locked["mac"]
        tracker_label = f"Tracker: {target[:14]}"
    else:
        tracker_label = "Tracker (select a device)"
    if alerts_unseen:
        alerts_label, alerts_color = f"Alerts ({alerts_unseen} new)", RED
    else:
        alerts_label, alerts_color = "Alerts", ORANGE
    flagged = followers_flagged()
    followers_label = f"Followers ({flagged}!)" if flagged else "Followers"
    return [
        (scan_label, scan_color, "scan"),
        ("Devices", CYAN, "devices"),
        (tracker_label, RED if locked else (80, 20, 20), "tracker"),
        (alerts_label, alerts_color, "alerts"),
        (followers_label, RED if flagged else ORANGE, "followers"),
        ("GPS", GREEN, "gps"),
        ("Power", RED, "power"),
        ("Back", ORANGE, "back"),
    ]

def get_power_buttons():
    return [
        ("SLEEP SCREEN", CYAN, "sleep"),
        ("RESTART", ORANGE, "restart"),
        ("SHUTDOWN", RED, "shutdown"),
        ("CALIBRATE TOUCH", GREEN, "calibrate"),
        ("Back", (150, 150, 150), "back"),
    ]

def power_button_rects():
    rects = []
    margin = 20
    buttons = get_power_buttons()
    btn_h = (H - margin * (len(buttons) + 1)) // len(buttons)
    y = margin
    for label, color, action in buttons:
        rects.append((pygame.Rect(margin, y, W - margin * 2, btn_h), label, color, action))
        y += btn_h + margin
    return rects

POWER_CONFIRM_RECT = pygame.Rect(40, 320, W - 80, 90)
POWER_CANCEL_RECT = pygame.Rect(40, 430, W - 80, 90)

def draw_power():
    canvas.fill(BLACK)
    draw_corner_brackets(canvas, RED)
    if power_pending:
        draw_center_text(canvas, f"CONFIRM {power_pending.upper()}?", font_med, RED, W // 2, 140)
        draw_center_text(canvas, "This will interrupt any active scan", font_small, ORANGE, W // 2, 190)
        pygame.draw.rect(canvas, RED, POWER_CONFIRM_RECT, width=4, border_radius=14)
        draw_center_text(canvas, f"CONFIRM {power_pending.upper()}", font_med, RED, POWER_CONFIRM_RECT.centerx, POWER_CONFIRM_RECT.centery)
        pygame.draw.rect(canvas, GREEN, POWER_CANCEL_RECT, width=3, border_radius=14)
        draw_center_text(canvas, "CANCEL", font_med, GREEN, POWER_CANCEL_RECT.centerx, POWER_CANCEL_RECT.centery)
        remaining = max(0, int(power_pending_until - time.time()))
        draw_center_text(canvas, f"auto-cancel in {remaining}s", font_tiny, (150, 150, 150), W // 2, 560)
        return
    draw_center_text(canvas, "POWER", font_med, RED, W // 2, 40)
    for rect, label, color, action in power_button_rects():
        pygame.draw.rect(canvas, color, rect, width=3, border_radius=12)
        draw_center_text(canvas, label, font_med, color, rect.centerx, rect.centery)

def execute_power_action(action):
    if action == "shutdown":
        os.system("sudo systemctl poweroff")
    elif action == "restart":
        os.system("sudo systemctl reboot")

def handle_power_tap(pos):
    global state, power_pending, power_pending_until, last_touch_time
    if power_pending:
        if POWER_CONFIRM_RECT.collidepoint(pos):
            action = power_pending
            power_pending = None
            execute_power_action(action)
        else:
            power_pending = None
        return
    for rect, label, color, action in power_button_rects():
        if rect.collidepoint(pos):
            if action == "back":
                state = STATE_MENU
            elif action == "sleep":
                last_touch_time = time.time() - IDLE_SLEEP_SEC - 1
                state = STATE_HOME
            elif action in ("shutdown", "restart"):
                power_pending = action
                power_pending_until = time.time() + 6
            elif action == "calibrate":
                enter_touch_cal()
            return

CAL_INSET = 60
CAL_TARGETS = [
    (CAL_INSET, CAL_INSET), (W - CAL_INSET, CAL_INSET),
    (W - CAL_INSET, H - CAL_INSET), (CAL_INSET, H - CAL_INSET),
    (W // 2, H // 2),
]
CAL_MAX_ERR = 25  # px; a worse fit means the taps were inconsistent
cal_raws = []
cal_result = None  # None while collecting taps, then (ok, message)

def solve3(m, v):
    """Solve a 3x3 linear system by Gauss-Jordan elimination; None if singular."""
    a = [list(row) + [v[i]] for i, row in enumerate(m)]
    for col in range(3):
        piv = max(range(col, 3), key=lambda r: abs(a[r][col]))
        if abs(a[piv][col]) < 1e-9:
            return None
        a[col], a[piv] = a[piv], a[col]
        for r in range(3):
            if r != col:
                k = a[r][col] / a[col][col]
                for c in range(col, 4):
                    a[r][c] -= k * a[col][c]
    return [a[i][3] / a[i][i] for i in range(3)]

def fit_affine(raws, targets):
    """Least-squares fit of canvas = affine(raw). Returns (coeffs, mean error in px) or (None, None)."""
    ata = [[0.0] * 3 for _ in range(3)]
    atx, aty = [0.0] * 3, [0.0] * 3
    for (rx, ry), (tx, ty) in zip(raws, targets):
        row = (rx, ry, 1.0)
        for i in range(3):
            atx[i] += row[i] * tx
            aty[i] += row[i] * ty
            for j in range(3):
                ata[i][j] += row[i] * row[j]
    px, py = solve3(ata, atx), solve3(ata, aty)
    if px is None or py is None:
        return None, None
    a, b, c, d, e, f = px + py
    errs = [math.hypot(a * rx + b * ry + c - tx, d * rx + e * ry + f - ty)
            for (rx, ry), (tx, ty) in zip(raws, targets)]
    return px + py, sum(errs) / len(errs)

def enter_touch_cal():
    global state, cal_raws, cal_result
    cal_raws = []
    cal_result = None
    state = STATE_TOUCH_CAL

def handle_cal_tap(raw_pos):
    global state, touch_cal, cal_result
    if cal_result is not None:
        state = STATE_POWER
        return
    cal_raws.append(raw_pos)
    if len(cal_raws) < len(CAL_TARGETS):
        return
    coeffs, err = fit_affine(cal_raws, CAL_TARGETS)
    if coeffs is None or err > CAL_MAX_ERR:
        cal_result = (False, "Taps were inconsistent. Old settings kept.")
        return
    try:
        with open(TOUCH_CAL_PATH, "w") as f:
            json.dump(dict(zip("abcdef", coeffs)), f)
    except OSError:
        cal_result = (False, "Couldn't save. Is field mode on?")
        return
    touch_cal = coeffs
    cal_result = (True, f"Average error {err:.1f} px")

def draw_touch_cal():
    canvas.fill(BLACK)
    if cal_result is not None:
        ok, msg = cal_result
        draw_center_text(canvas, "CALIBRATED" if ok else "CALIBRATION FAILED", font_med, GREEN if ok else RED, W // 2, H // 2 - 40)
        draw_center_text(canvas, msg, font_small, ORANGE, W // 2, H // 2 + 10)
        draw_center_text(canvas, "TAP ANYWHERE TO GO BACK", font_tiny, ORANGE, W // 2, H // 2 + 60)
        return
    tx, ty = CAL_TARGETS[len(cal_raws)]
    pygame.draw.line(canvas, RED, (tx - 30, ty), (tx + 30, ty), 2)
    pygame.draw.line(canvas, RED, (tx, ty - 30), (tx, ty + 30), 2)
    pygame.draw.circle(canvas, RED, (tx, ty), 18, 2)
    pygame.draw.circle(canvas, RED, (tx, ty), 3)
    draw_center_text(canvas, "TOUCH CALIBRATION", font_med, CYAN, W // 2, 260)
    draw_center_text(canvas, f"Tap the center of the target ({len(cal_raws) + 1} of {len(CAL_TARGETS)})", font_small, ORANGE, W // 2, 300)
    draw_center_text(canvas, "A fingernail or stylus is most accurate", font_tiny, (150, 150, 150), W // 2, 330)

def button_rects():
    rects = []
    margin = 20
    buttons = get_menu_buttons()
    btn_h = (H - margin * (len(buttons) + 1)) // len(buttons)
    y = margin
    for label, color, action in buttons:
        rects.append((pygame.Rect(margin, y, W - margin * 2, btn_h), label, color, action))
        y += btn_h + margin
    return rects

def draw_menu():
    canvas.fill(BLACK)
    draw_corner_brackets(canvas, ORANGE)
    for rect, label, color, action in button_rects():
        pygame.draw.rect(canvas, color, rect, width=3, border_radius=12)
        draw_center_text(canvas, label, font_med, color, rect.centerx, rect.centery)

def on_pointer_down(raw_pos):
    global state, row_down_time, row_down_idx, tracker_mode
    pos = raw_to_canvas(raw_pos)
    if state == STATE_HOME:
        if HOME_SCAN_RECT.collidepoint(pos):
            request_scan_toggle()
            return
        if HOME_TRACK_RECT.collidepoint(pos):
            if locked is not None:
                enter_tracker_screen()
            else:
                print("No device locked -- open Devices and tap one first", flush=True)
            return
        state = STATE_MENU
        return
    if state == STATE_MENU:
        for rect, label, color, action in button_rects():
            if rect.collidepoint(pos):
                if action == "back":
                    state = STATE_HOME
                elif action == "scan":
                    request_scan_toggle()
                elif action == "devices":
                    enter_devices_screen()
                elif action == "tracker":
                    if locked is None:
                        print("No device locked -- open Devices and tap one first", flush=True)
                    else:
                        enter_tracker_screen()
                elif action == "alerts":
                    enter_alerts_screen()
                elif action == "followers":
                    enter_followers_screen()
                elif action == "gps":
                    state = STATE_GPS
                elif action == "power":
                    state = STATE_POWER
                else:
                    print(f"TODO: implement {label}", flush=True)
                return
        return
    if state == STATE_DEVICES:
        if handle_devices_controls(pos):
            return
        row_down_idx = row_index_at(pos)
        row_down_time = time.time() if row_down_idx is not None else None
        return
    if state == STATE_TRACKER:
        if TRACKER_MODE_HIT.collidepoint(pos):
            tracker_mode = "spectrum" if tracker_mode == "pulse" else "pulse"
        else:
            state = STATE_MENU
        return
    if state == STATE_DEVICE_DETAIL:
        state = STATE_DEVICES
        return
    if state == STATE_GPS:
        state = STATE_MENU
        return
    if state == STATE_POWER:
        handle_power_tap(pos)
        return
    if state == STATE_TOUCH_CAL:
        handle_cal_tap(raw_pos)
        return
    if state == STATE_ALERTS:
        handle_alerts_tap(pos)
        return
    if state == STATE_FOLLOWERS:
        if handle_followers_controls(pos):
            return
        row_down_idx = follow_row_at(pos)
        row_down_time = time.time() if row_down_idx is not None else None

def on_pointer_up(raw_pos):
    global row_down_time, row_down_idx
    if state not in (STATE_DEVICES, STATE_FOLLOWERS) or row_down_time is None:
        row_down_time = None
        row_down_idx = None
        return
    idx = row_down_idx
    duration = time.time() - row_down_time
    row_down_time = None
    row_down_idx = None
    if state == STATE_FOLLOWERS:
        resolve_follow_release(idx, duration)
    else:
        resolve_row_release(idx, duration)

def stop_all_sources_on_startup():
    sources = get_sources()
    if sources:
        for s in sources:
            uuid = s.get("kismet.datasource.uuid", "")
            if uuid:
                api_cmd(f"/datasource/by-uuid/{uuid}/close_source.cmd")

def poll_worker():
    """All network I/O runs here so the render loop never blocks on Kismet or PiSugar."""
    global last_poll, devices_last_poll, tracker_last_poll, detail_last_poll, scan_request, alerts_last_poll, follow_last_poll
    while True:
        if screen_asleep:
            time.sleep(0.25)
            continue
        try:
            if scan_request:
                cmd, scan_request = scan_request, None
                set_scan(cmd)
                last_poll = 0
            now = time.time()
            if now - last_poll >= poll_interval:
                last_poll = now
                poll_kismet()
            # alerts poll on every screen so the Home badge stays current
            if not data["error"] and now - alerts_last_poll >= alerts_poll_interval:
                alerts_last_poll = now
                poll_alerts()
            # follower detection runs on every screen while scanning
            if not data["error"] and data.get("scanning") and now - follow_last_poll >= follow_poll_interval:
                follow_last_poll = now
                poll_followers()
            if state == STATE_DEVICES and now - devices_last_poll >= devices_poll_interval:
                devices_last_poll = now
                refresh_devices()
            if state == STATE_TRACKER and now - tracker_last_poll >= tracker_poll_interval:
                tracker_last_poll = now
                poll_tracker()
            manage_channel_lock()
            if state == STATE_DEVICE_DETAIL and now - detail_last_poll >= detail_poll_interval:
                detail_last_poll = now
                refresh_details()
        except Exception as e:
            print(f"poll worker error: {e!r}", flush=True)
        time.sleep(0.05)

stop_all_sources_on_startup()
threading.Thread(target=poll_worker, daemon=True).start()

running = True
asleep_frames = 0
while running:
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
        elif event.type in (pygame.MOUSEBUTTONDOWN, pygame.FINGERDOWN):
            raw = event.pos if event.type == pygame.MOUSEBUTTONDOWN else (int(event.x * W), int(event.y * H))
            was_asleep = screen_asleep
            last_touch_time = time.time()
            if was_asleep:
                screen_asleep = False
                last_poll = 0
            else:
                on_pointer_down(raw)
        elif event.type in (pygame.MOUSEBUTTONUP, pygame.FINGERUP):
            raw = event.pos if event.type == pygame.MOUSEBUTTONUP else (int(event.x * W), int(event.y * H))
            on_pointer_up(raw)

    now = time.time()
    idle = now - last_touch_time
    if idle >= IDLE_SLEEP_SEC:
        screen_asleep = True
        set_backlight(0.03)
    elif idle >= IDLE_DIM_SEC:
        screen_asleep = False
        set_backlight(0.35)
    else:
        screen_asleep = False
        set_backlight(1.0)

    if screen_asleep:
        # Two black frames so both display buffers are blank, then idle cheaply.
        if asleep_frames < 2:
            screen.fill(BLACK)
            pygame.display.flip()
            asleep_frames += 1
        clock.tick(4)
        continue
    asleep_frames = 0

    elapsed = now - start_time
    if state == STATE_HOME:
        draw_home(elapsed)
    elif state == STATE_MENU:
        draw_menu()
    elif state == STATE_DEVICES:
        draw_devices()
    elif state == STATE_TRACKER:
        if tracker_mode == "spectrum":
            draw_tracker_spectrum(elapsed)
        else:
            draw_tracker(elapsed)
    elif state == STATE_DEVICE_DETAIL:
        draw_device_detail()
    elif state == STATE_GPS:
        draw_gps(elapsed)
    elif state == STATE_ALERTS:
        draw_alerts()
    elif state == STATE_FOLLOWERS:
        draw_followers()
    elif state == STATE_POWER:
        if power_pending and now > power_pending_until:
            power_pending = None
        draw_power()
    elif state == STATE_TOUCH_CAL:
        draw_touch_cal()

    if state != STATE_TOUCH_CAL:
        draw_battery_indicator(canvas)

    if idle >= IDLE_DIM_SEC:
        canvas.blit(DIM_OVERLAY, (0, 0))

    screen.blit(pygame.transform.rotate(canvas, 180), (0, 0))
    pygame.display.flip()
    clock.tick(30)

pygame.quit()
