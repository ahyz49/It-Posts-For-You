#!/usr/bin/env python3
"""Render a quote onto a 1600x2000 (4:5) branded image.

Background priority:
  1. a photo from ./backgrounds (jpg/png), rotated so each is used once before repeating
  2. a procedurally generated dark "spotlit room" scene, different every day

Branding (edit brand.json): monogram at top, watermark near the bottom.
"""
import json
import math
import os
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
BG_DIR = HERE / "backgrounds"
BRAND_FILE = HERE / "brand.json"
W = 1600          # layout width; height varies per format
FEED = (1600, 2000)   # 4:5 feed post
STORY = (1600, 2844)  # 9:16, downscaled to 1080x1920 on save

# Fonts: Arial Bold for the quote, Georgia (bold + regular) for monogram/watermark.
# Both ship with every Windows 10/11 install in C:\Windows\Fonts. Fonts installed
# "for me only" live in %LOCALAPPDATA%\Microsoft\Windows\Fonts and are searched too.
# To use a different font, put its full path first in the list, e.g.
#   r"C:\Windows\Fonts\segoeuib.ttf"
FONT_DIRS = [
    Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
    Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts",
    # fallbacks so the same code still renders on macOS / Linux
    Path("/System/Library/Fonts/Supplemental"),
    Path("/Library/Fonts"),
    Path("/usr/share/fonts/truetype/liberation"),
    Path("/usr/share/fonts/truetype/dejavu"),
]


def find_font(*names: str) -> str | None:
    for name in names:
        if Path(name).is_absolute() and Path(name).exists():
            return name
        for d in FONT_DIRS:
            p = d / name
            if p.exists():
                return str(p)
    return None


QUOTE_FONT = find_font("arialbd.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf")
SERIF_FONT = find_font("georgiab.ttf", "Georgia Bold.ttf", "LiberationSerif-Bold.ttf", "DejaVuSerif-Bold.ttf")
SERIF_REG = find_font("georgia.ttf", "Georgia.ttf", "LiberationSerif-Regular.ttf", "DejaVuSerif.ttf")

DEFAULT_BRAND = {
    "monogram": "SJ",
    "brand_name": "",
    "watermark": "SJ",
    "gold_light": [245, 215, 122],
    "gold_dark": [184, 134, 11],
}


def load_brand() -> dict:
    b = dict(DEFAULT_BRAND)
    if BRAND_FILE.exists():
        # utf-8-sig: Notepad may save a byte-order mark, which json.loads rejects
        b.update(json.loads(BRAND_FILE.read_text(encoding="utf-8-sig")))
    return b


# ---------------------------------------------------------------- backgrounds
def _glow(size, center, radius, color, strength):
    """Soft radial light on a transparent layer."""
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cx, cy = center
    d.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=color + (int(255 * strength),))
    return layer.filter(ImageFilter.GaussianBlur(radius * 0.6))


def _spot_cone(size, origin, down_to, half_width, color, strength):
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    ox, oy = origin
    d.polygon([(ox, oy), (ox - half_width, down_to), (ox + half_width, down_to)], fill=color + (int(255 * strength),))
    return layer.filter(ImageFilter.GaussianBlur(90))


def procedural_background(seed: int, H: int) -> Image.Image:
    rng = random.Random(seed)
    # wall tint: mostly neutral, sometimes slightly warm / cool / green / navy
    tint = rng.choice([(0, 0, 0), (6, 3, 0), (0, 2, 6), (0, 4, 2), (4, 0, 4), (3, 3, 0)])
    top = tuple(18 + t for t in tint)
    bottom = tuple(6 + t // 2 for t in tint)
    img = Image.new("RGB", (W, H), top)
    px = img.load()
    for y in range(H):
        f = y / H
        c = tuple(int(top[i] * (1 - f) + bottom[i] * f) for i in range(3))
        for x in range(W):
            px[x, y] = c

    img = img.convert("RGBA")
    warm = rng.choice([(255, 196, 120), (255, 214, 150), (255, 230, 190), (240, 200, 160), (220, 220, 255)])
    style = rng.choice(["two_lamps", "two_lamps", "center_spot", "window_beam", "bokeh"])

    if style == "two_lamps":
        for side in (-1, 1):
            x = W // 2 + side * rng.randint(560, 720)
            y = rng.randint(560, 760)
            img.alpha_composite(_glow(img.size, (x, y + 60), rng.randint(160, 240), warm, 0.55))
            img.alpha_composite(_spot_cone(img.size, (x, y), H - 300, rng.randint(260, 420), warm, 0.22))
    elif style == "center_spot":
        img.alpha_composite(_glow(img.size, (W // 2, rng.randint(150, 350)), rng.randint(450, 650), warm, 0.35))
        img.alpha_composite(_spot_cone(img.size, (W // 2, 0), H - 300, rng.randint(500, 800), warm, 0.15))
    elif style == "window_beam":
        side = rng.choice([-1, 1])
        for i in range(3):
            layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(layer)
            x0 = W // 2 + side * (300 + i * 220)
            d.polygon([(x0, 0), (x0 + 90, 0), (x0 - side * 500 + 90, H), (x0 - side * 500, H)], fill=warm + (40,))
            img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(40)))
    elif style == "bokeh":
        for _ in range(rng.randint(14, 24)):
            x, y = rng.randint(0, W), rng.randint(0, H - 400)
            r = rng.randint(20, 90)
            img.alpha_composite(_glow(img.size, (x, y), r, warm, rng.uniform(0.08, 0.25)))

    # floor
    floor_y = H - rng.randint(300, 380)
    floor_pal = rng.choice([
        ((150, 105, 60), (90, 60, 30)),   # oak
        ((95, 62, 38), (45, 28, 16)),     # walnut
        ((70, 70, 72), (30, 30, 32)),     # concrete
        ((120, 90, 60), (60, 40, 25)),    # honey
        ((40, 40, 44), (18, 18, 20)),     # slate
    ])
    floor = Image.new("RGBA", (W, H - floor_y))
    fd = ImageDraw.Draw(floor)
    fh = H - floor_y
    for y in range(fh):
        f = y / fh
        c = tuple(int(floor_pal[0][i] * f + floor_pal[1][i] * (1 - f)) for i in range(3))
        fd.line([(0, y), (W, y)], fill=c + (255,))
    # plank lines in perspective
    for k in range(-6, 7):
        x_far = W // 2 + k * 110
        x_near = W // 2 + k * 260
        fd.line([(x_far, 0), (x_near, fh)], fill=(0, 0, 0, 60), width=2)
    floor = floor.filter(ImageFilter.GaussianBlur(1))
    img.alpha_composite(floor, (0, floor_y))
    # floor reflection of light + baseboard
    img.alpha_composite(_glow(img.size, (W // 2, floor_y + 40), 500, warm, 0.18))
    d = ImageDraw.Draw(img)
    d.line([(0, floor_y), (W, floor_y)], fill=(10, 10, 10, 255), width=6)

    # vignette
    vig = Image.new("L", (W, H), 0)
    vd = ImageDraw.Draw(vig)
    vd.ellipse([-W * 0.25, -H * 0.2, W * 1.25, H * 1.2], fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(260))
    dark = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    dark.putalpha(Image.eval(vig, lambda v: int((255 - v) * 0.85)))
    img.alpha_composite(dark)

    # subtle grain
    noise = Image.effect_noise((W, H), 12).convert("RGBA")
    noise.putalpha(18)
    img.alpha_composite(noise)
    return img.convert("RGB")


def photo_background(path: Path, H: int) -> Image.Image:
    im = Image.open(path).convert("RGB")
    # cover-crop to 4:5
    scale = max(W / im.width, H / im.height)
    im = im.resize((math.ceil(im.width * scale), math.ceil(im.height * scale)), Image.LANCZOS)
    left, top = (im.width - W) // 2, (im.height - H) // 2
    return im.crop((left, top, left + W, top + H))


def pick_background(index: int, seed: int, H: int) -> tuple[Image.Image, str]:
    photos = sorted(p for p in BG_DIR.glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))
    if photos:
        p = photos[index % len(photos)]
        return photo_background(p, H), p.name
    return procedural_background(seed, H), f"procedural:{seed}"


# ---------------------------------------------------------------- text helpers
def gold_text(text: str, font: ImageFont.FreeTypeFont, light, dark) -> Image.Image:
    """Text filled with a vertical gold gradient, on a transparent layer."""
    bbox = font.getbbox(text)
    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    mask = Image.new("L", (w + 8, h + 8), 0)
    ImageDraw.Draw(mask).text((4 - bbox[0], 4 - bbox[1]), text, font=font, fill=255)
    grad = Image.new("RGBA", mask.size)
    gd = ImageDraw.Draw(grad)
    for y in range(mask.size[1]):
        f = y / max(1, mask.size[1] - 1)
        # light -> dark -> light shimmer
        f2 = abs(math.sin(f * math.pi))
        c = tuple(int(light[i] * (1 - f2 * 0.55) + dark[i] * (f2 * 0.55)) for i in range(3))
        gd.line([(0, y), (mask.size[0], y)], fill=c + (255,))
    grad.putalpha(mask)
    return grad


def wrap(text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    lines = []
    for para in text.split("\n"):
        words = para.split()
        if not words:
            lines.append("")
            continue
        cur = words[0]
        for w in words[1:]:
            if font.getlength(cur + " " + w) <= max_w:
                cur += " " + w
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


def small_caps(draw, xy, text, size, fill, big_font_path, spacing=4):
    """Render 'SigmaPower' style small caps, centred on xy[0]."""
    big = ImageFont.truetype(big_font_path, size)
    small = ImageFont.truetype(big_font_path, int(size * 0.78))
    parts = [(ch.upper(), big if ch.isupper() or not ch.isalpha() else small) for ch in text]
    total = sum(f.getlength(c) for c, f in parts) + spacing * (len(parts) - 1)
    x = xy[0] - total / 2
    for c, f in parts:
        draw.text((x, xy[1]), c, font=f, fill=fill, anchor="ls")
        x += f.getlength(c) + spacing


# ---------------------------------------------------------------- main render
def render(quote: str, out_path: Path, index: int = 0, seed: int | None = None, size: tuple[int, int] = FEED) -> Path:
    missing = [n for n, f in (("Arial Bold", QUOTE_FONT), ("Georgia Bold", SERIF_FONT), ("Georgia", SERIF_REG)) if not f]
    if missing:
        raise FileNotFoundError(f"font(s) not found: {', '.join(missing)}. Edit the font lists at the top of render.py.")
    _, H = size
    story = H > 2400
    brand = load_brand()
    light, dark = tuple(brand["gold_light"]), tuple(brand["gold_dark"])
    seed = seed if seed is not None else random.randrange(1 << 30)
    img, bg_name = pick_background(index, seed, H)
    img = img.convert("RGBA")

    # a gentle darkening band behind the text region keeps photos legible
    band = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(band)
    band_top = int(H * (0.30 if story else 0.19))
    bd.rectangle([0, band_top, W, band_top + 770], fill=(0, 0, 0, 70))
    img.alpha_composite(band.filter(ImageFilter.GaussianBlur(120)))

    draw = ImageDraw.Draw(img)

    # --- monogram at top
    mono_font = ImageFont.truetype(SERIF_FONT, 170)
    mono = gold_text(brand["monogram"], mono_font, light, dark)
    cx, cy = W // 2, int(H * (0.14 if story else 0.1075))
    ring_r = 125
    draw.ellipse([cx - ring_r, cy - ring_r, cx + ring_r, cy + ring_r], outline=tuple(light) + (230,), width=5)
    draw.ellipse([cx - ring_r + 12, cy - ring_r + 12, cx + ring_r - 12, cy + ring_r - 12], outline=tuple(dark) + (160,), width=2)
    img.alpha_composite(mono, (cx - mono.width // 2, cy - mono.height // 2 + 4))
    draw = ImageDraw.Draw(img)
    if brand.get("brand_name"):
        name_font = ImageFont.truetype(SERIF_FONT, 54)
        name = gold_text(brand["brand_name"].upper(), name_font, light, dark)
        img.alpha_composite(name, (cx - name.width // 2, cy + ring_r + 28))
        draw = ImageDraw.Draw(img)

    # --- quote, left aligned, auto-fit
    left, max_w = 290, 1060
    size = 112
    while True:
        qfont = ImageFont.truetype(QUOTE_FONT, size)
        lines = wrap(quote, qfont, max_w)
        line_h = int(size * 1.22)
        if len(lines) * line_h <= 820 or size <= 70:
            break
        size -= 6
    y = int(H * (0.34 if story else 0.235))
    for ln in lines:
        # soft shadow for legibility on lighter photos
        draw.text((left + 3, y + 4), ln, font=qfont, fill=(0, 0, 0, 140))
        draw.text((left, y), ln, font=qfont, fill=(255, 255, 255, 255))
        y += line_h

    # --- watermark
    small_caps(draw, (W // 2, int(H * (0.80 if story else 0.82))), brand["watermark"], 64, (235, 235, 235, 235), SERIF_REG, spacing=5)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    final = img.convert("RGB")
    if story:
        final = final.resize((1080, 1920), Image.LANCZOS)
    final.save(out_path, "JPEG", quality=92, optimize=True)
    return out_path


if __name__ == "__main__":
    import sys
    q = sys.argv[1] if len(sys.argv) > 1 else "Small money saved every day is big money one day."
    for i in range(int(sys.argv[2]) if len(sys.argv) > 2 else 1):
        p = render(q, HERE / "out" / f"preview_{i}.jpg", index=i, seed=1000 + i)
        print(p)
        print(render(q, HERE / "out" / f"preview_{i}_story.jpg", index=i, seed=1000 + i, size=STORY))
