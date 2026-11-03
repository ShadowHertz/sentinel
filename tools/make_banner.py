"""Draw media/banner.png and media/social-preview.png as a night-city scene,
in the device's own UI colors (Flipper orange + the tracker's cyan/green/red gradient).

  py tools/make_banner.py
"""

import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
MEDIA = ROOT / "media"
MEDIA.mkdir(exist_ok=True)

BG_TOP, BG_BOTTOM = (17, 20, 28), (27, 31, 43)
TEXT = (216, 222, 233)
BUILDING = (33, 38, 54)
PINK, ROSE, BLUE, LAVENDER = (255, 130, 0), (57, 255, 136), (0, 220, 255), (255, 59, 59)
SUFFIX = ""


def font(size, bold=True):
    name = "consolab.ttf" if bold else "consola.ttf"
    try:
        return ImageFont.truetype(f"C:/Windows/Fonts/{name}", size)
    except OSError:
        return ImageFont.load_default()


def gradient(w, h):
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        d.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM)))
    return img


def skyline(img, rng, base_y, max_h):
    """Blocky buildings with a scatter of lit pink/blue windows."""
    d = ImageDraw.Draw(img)
    x = 0
    while x < img.width:
        bw, bh = rng.randint(40, 110), rng.randint(max_h // 3, max_h)
        top = base_y - bh
        d.rectangle([x, top, x + bw, base_y], fill=BUILDING)
        for wy in range(top + 10, base_y - 8, 14):
            for wx in range(x + 8, x + bw - 8, 12):
                if rng.random() < 0.18:
                    d.rectangle([wx, wy, wx + 5, wy + 7], fill=rng.choice([PINK, PINK, ROSE, BLUE]))
        x += bw + rng.randint(2, 10)


def equalizer(img, rng, x0, x1, base_y, max_h):
    d = ImageDraw.Draw(img)
    for x in range(x0, x1, 14):
        h = int(max_h * (0.2 + 0.8 * rng.random() ** 2))
        d.rectangle([x, base_y - h, x + 8, base_y], fill=TEXT if rng.random() < 0.7 else ROSE)


def glow_text(img, xy, text, fnt, color):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).text(xy, text, font=fnt, fill=color + (255,))
    img.paste(Image.new("RGB", img.size, color), mask=layer.filter(ImageFilter.GaussianBlur(10)).split()[3])
    ImageDraw.Draw(img).text(xy, text, font=fnt, fill=color)


def window_dots(d, x, y):
    for i, c in enumerate((PINK, LAVENDER, BLUE)):
        d.ellipse([x + i * 22, y, x + i * 22 + 12, y + 12], fill=c)


def banner():
    rng = random.Random(7)
    img = gradient(1280, 320)
    skyline(img, rng, 320, 150)
    d = ImageDraw.Draw(img)
    # terminal-window card behind the title
    d.rounded_rectangle([50, 40, 760, 250], radius=10, fill=(27, 31, 43), outline=(52, 58, 76), width=2)
    window_dots(d, 70, 56)
    d.text((150, 52), "sentinel@pi4 ~ kismet", font=font(18, bold=False), fill=(92, 99, 120))
    glow_text(img, (78, 88), "SENTINEL", font(118), PINK)
    ImageDraw.Draw(img).text((84, 212), "> passive RF survey  //  listens, never transmits",
                             font=font(22, bold=False), fill=BLUE)
    equalizer(img, rng, 860, 1240, 250, 150)
    img.save(MEDIA / f"banner{SUFFIX}.png")


def social_preview():
    rng = random.Random(3)
    img = gradient(1280, 640)
    skyline(img, rng, 640, 260)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([60, 70, 900, 470], radius=14, fill=(27, 31, 43), outline=(52, 58, 76), width=2)
    window_dots(d, 84, 90)
    glow_text(img, (100, 140), "SENTINEL", font(140), PINK)
    d = ImageDraw.Draw(img)
    d.text((106, 300), "Handheld passive RF survey device", font=font(36), fill=TEXT)
    d.text((106, 355), "Raspberry Pi 4 · Kismet · GPS · touchscreen", font=font(28, bold=False), fill=BLUE)
    d.text((106, 400), "receive-only by design", font=font(28, bold=False), fill=LAVENDER)
    equalizer(img, rng, 960, 1230, 470, 220)
    img.save(MEDIA / f"social-preview{SUFFIX}.png")


if __name__ == "__main__":
    banner()
    social_preview()
    print(f"wrote media/banner{SUFFIX}.png and media/social-preview{SUFFIX}.png")
