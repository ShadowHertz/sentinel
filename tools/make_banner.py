"""Draw media/banner.png and media/social-preview.png as a radar HUD that mirrors the
device's own Home screen: cyan corner brackets, a green sweep, Flipper-orange title,
and blips colored on the tracker's proximity gradient (cyan far -> red close).

  py tools/make_banner.py

The HUD numbers are decorative, not from a real scan.
"""

import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
MEDIA = ROOT / "media"
MEDIA.mkdir(exist_ok=True)

BG_TOP, BG_BOTTOM = (10, 13, 22), (20, 25, 38)
GRID = (18, 23, 35)
ORANGE, ORANGE_HI = (255, 130, 0), (255, 170, 40)
CYAN, GREEN, RED = (0, 220, 255), (57, 255, 136), (255, 59, 59)
RING, AXIS = (0, 110, 130), (0, 80, 95)
LABEL = (120, 130, 150)
PROXIMITY = [CYAN, GREEN, ORANGE, RED]


def font(size, bold=True):
    name = "consolab.ttf" if bold else "consola.ttf"
    try:
        return ImageFont.truetype(f"C:/Windows/Fonts/{name}", size)
    except OSError:
        return ImageFont.load_default()


def lerp(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def proximity_color(t):
    """0 = far (cyan) ... 1 = very close (red), same gradient as the tracker screen."""
    t = max(0.0, min(0.999, t)) * (len(PROXIMITY) - 1)
    i = int(t)
    return lerp(PROXIMITY[i], PROXIMITY[i + 1], t - i)


def background(w, h):
    img = Image.new("RGBA", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):
        d.line([(0, y), (w, y)], fill=lerp(BG_TOP, BG_BOTTOM, y / h))
    for x in range(0, w, 32):
        d.line([(x, 0), (x, h)], fill=GRID)
    for y in range(0, h, 32):
        d.line([(0, y), (w, y)], fill=GRID)
    return img


def brackets(img, inset=14, arm=34, width=3):
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = inset, inset, img.width - inset, img.height - inset
    for cx, cy, sx, sy in [(x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)]:
        d.line([(cx, cy), (cx + sx * arm, cy)], fill=CYAN, width=width)
        d.line([(cx, cy), (cx, cy + sy * arm)], fill=CYAN, width=width)


def radar(img, rng, cx, cy, r, blip_count, heading=-35):
    sweep = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(sweep)
    for i in range(60):
        alpha = max(0, int(110 - i * 1.8))
        sd.pieslice([cx - r, cy - r, cx + r, cy + r], heading - (i + 1) * 1.5, heading - i * 1.5,
                    fill=GREEN + (alpha,))
    img.alpha_composite(sweep)

    d = ImageDraw.Draw(img)
    for rr in (r, r * 0.68, r * 0.36):
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=RING, width=2)
    d.line([(cx - r, cy), (cx + r, cy)], fill=AXIS)
    d.line([(cx, cy - r), (cx, cy + r)], fill=AXIS)
    a = math.radians(heading)
    d.line([(cx, cy), (cx + r * math.cos(a), cy + r * math.sin(a))], fill=GREEN, width=3)

    # blips spread around the scope, kept apart so they read as separate devices
    blips = Image.new("RGBA", img.size, (0, 0, 0, 0))
    bd = ImageDraw.Draw(blips)
    placed = []
    while len(placed) < blip_count:
        dist = rng.uniform(0.18, 0.92)
        ang = rng.uniform(0, 2 * math.pi)
        x, y = cx + dist * r * math.cos(ang), cy + dist * r * math.sin(ang)
        if any(math.hypot(x - px, y - py) < r * 0.13 for px, py in placed):
            continue
        placed.append((x, y))
        col = proximity_color(1 - dist)
        s = r * (0.035 if dist > 0.5 else 0.042)
        bd.ellipse([x - s * 2, y - s * 2, x + s * 2, y + s * 2], fill=col + (55,))
        bd.ellipse([x - s, y - s, x + s, y + s], fill=col + (255,))
    img.alpha_composite(blips.filter(ImageFilter.GaussianBlur(0.6)))


def glow_text(img, xy, text, fnt, color, glow, radius):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).text(xy, text, font=fnt, fill=glow + (255,))
    blurred = layer.filter(ImageFilter.GaussianBlur(radius))
    img.alpha_composite(blurred)
    img.alpha_composite(blurred)
    ImageDraw.Draw(img).text(xy, text, font=fnt, fill=color)


def hud_line(img, x, y, size):
    d = ImageDraw.Draw(img)
    label_font, value_font = font(size, bold=False), font(size)
    for label, value, color in [("WIFI", "214", GREEN), ("BLE", "87", CYAN), ("GPS", "3D", GREEN), ("RX", "ONLY", RED)]:
        d.text((x, y), label, font=label_font, fill=LABEL)
        x += d.textlength(label + " ", font=label_font)
        d.text((x, y), value, font=value_font, fill=color)
        x += d.textlength(value, font=value_font) + size * 1.75


def banner():
    img = background(1280, 320)
    radar(img, random.Random(7), 1060, 160, 135, blip_count=14)
    brackets(img)
    glow_text(img, (70, 78), "SENTINEL", font(104), ORANGE_HI, ORANGE, 12)
    ImageDraw.Draw(img).text((74, 190), "> passive RF survey  //  listens, never transmits",
                             font=font(22, bold=False), fill=CYAN)
    hud_line(img, 74, 230, 16)
    img.convert("RGB").save(MEDIA / "banner.png")


def social_preview():
    # GitHub crops social previews at the edges, so everything stays 40+ px inside
    img = background(1280, 640)
    radar(img, random.Random(7), 1000, 320, 220, blip_count=18)
    brackets(img, inset=24, arm=50, width=4)
    glow_text(img, (90, 170), "SENTINEL", font(140), ORANGE_HI, ORANGE, 16)
    d = ImageDraw.Draw(img)
    d.text((96, 330), "Handheld passive RF survey device", font=font(34), fill=(200, 208, 222))
    d.text((96, 382), "Raspberry Pi 4 · Kismet · GPS · touchscreen", font=font(26, bold=False), fill=CYAN)
    hud_line(img, 96, 440, 22)
    img.convert("RGB").save(MEDIA / "social-preview.png")


if __name__ == "__main__":
    banner()
    social_preview()
    print("wrote media/banner.png and media/social-preview.png")
