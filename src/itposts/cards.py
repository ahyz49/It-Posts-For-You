"""Quote cards and Story text.

render_quote()     a quote on a branded background: feed 1080x1350 (4:5) or Story 1080x1920 (9:16).
                   The same quote gets the same background in both sizes (the seed comes from the
                   text), so a quote posted to the feed and as a Story look like a pair.
add_story_text()   draws the optional title + description on a Story picture, on a dark fade
                   so it reads on light and dark photos, kept clear of Facebook's own Story buttons.
story_text_layer() the same text as a transparent layer, laid over Story videos by ffmpeg.

Long text never overflows: the font shrinks to a minimum size, then lines are cut with "...".
Ported from legacy/fb-poster/render.py (same look), made faster and auto-fitting.
"""

from __future__ import annotations

import hashlib
import math
import os
import random
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

FEED_SIZE = (1080, 1350)
STORY_SIZE = (1080, 1920)
_W = 1600                         # quote cards are drawn 1600 wide, then scaled to 1080
PHOTO_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp")
ELLIPSIS = "…"

# ---------------------------------------------------------------- fonts

# Windows 10/11 always has Arial and Georgia. The others let the same code run on Linux (CI) and
# macOS. If none is found, Pillow's built-in font is used, so rendering never fails.
FONT_DIRS = [
    Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
    Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts",
    Path("/System/Library/Fonts/Supplemental"),
    Path("/Library/Fonts"),
    Path("/usr/share/fonts/truetype/liberation"),
    Path("/usr/share/fonts/truetype/dejavu"),
]
FONTS = {
    "bold": ("arialbd.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"),
    "regular": ("arial.ttf", "Arial.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf"),
    "serif_bold": ("georgiab.ttf", "Georgia Bold.ttf", "LiberationSerif-Bold.ttf", "DejaVuSerif-Bold.ttf"),
    "serif": ("georgia.ttf", "Georgia.ttf", "LiberationSerif-Regular.ttf", "DejaVuSerif.ttf"),
}


@cache
def font_path(kind: str) -> str | None:
    for name in FONTS[kind]:
        for d in FONT_DIRS:
            p = d / name
            if p.is_file():
                return str(p)
    return None


@cache
def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    path = font_path(kind)
    return ImageFont.truetype(path, size) if path else ImageFont.load_default(size)


# ---------------------------------------------------------------- brand


@dataclass(frozen=True)
class Brand:
    monogram: str = ""            # 1–3 letters in a gold ring at the top; empty = no ring
    name: str = ""                # under the monogram; optional
    watermark: str = ""           # small line near the bottom, e.g. "Follow for daily motivation"
    gold_light: tuple[int, int, int] = (245, 215, 122)
    gold_dark: tuple[int, int, int] = (184, 134, 11)

    @classmethod
    def from_settings(cls, s) -> Brand:
        return cls(s.brand_monogram, s.brand_name, s.brand_watermark,
                   tuple(s.brand_gold_light), tuple(s.brand_gold_dark))


def quote_seed(text: str) -> int:
    """Same quote → same background, in the feed and in the Story."""
    return int.from_bytes(hashlib.sha256(" ".join(text.split()).encode()).digest()[:4], "big")


# ---------------------------------------------------------------- text fitting


def wrap(text: str, fnt: ImageFont.FreeTypeFont, max_w: float) -> list[str]:
    """Word-wrap to max_w pixels. Words too long for a line are split."""
    lines: list[str] = []
    for para in text.splitlines() or [""]:
        cur = ""
        for word in para.split():
            while fnt.getlength(word) > max_w and len(word) > 1:   # very long word / URL
                cut = len(word)
                while cut > 1 and fnt.getlength(word[:cut]) > max_w:
                    cut -= 1
                if cur:
                    lines.append(cur)
                    cur = ""
                lines.append(word[:cut])
                word = word[cut:]
            trial = f"{cur} {word}".strip()
            if cur and fnt.getlength(trial) > max_w:
                lines.append(cur)
                cur = word
            else:
                cur = trial
        lines.append(cur)
    while lines and not lines[-1]:
        lines.pop()
    return lines


def _clip(lines: list[str], max_lines: int, fnt: ImageFont.FreeTypeFont, max_w: float) -> list[str]:
    """Keep max_lines lines, ending the last one with "..." if anything was cut."""
    if len(lines) <= max_lines:
        return lines
    kept = lines[:max_lines]
    last = kept[-1].rstrip(" .,;:")
    while last and fnt.getlength(last + ELLIPSIS) > max_w:
        last = last[:-1].rstrip()
    kept[-1] = last + ELLIPSIS
    return kept


@dataclass
class Block:
    """Lines of one font, ready to draw."""

    lines: list[str]
    fnt: ImageFont.FreeTypeFont
    size: int
    line_h: int

    @property
    def height(self) -> int:
        return len(self.lines) * self.line_h


def fit(text: str, kind: str, max_w: float, max_h: float, start: int, smallest: int,
        spacing: float = 1.22, max_lines: int = 0) -> Block:
    """Largest font size (start → smallest) at which text fits max_w × max_h; cut if it never does."""
    size = start
    while True:
        fnt = font(kind, size)
        lines = wrap(text, fnt, max_w)
        line_h = max(1, int(size * spacing))
        too_many = max_lines and len(lines) > max_lines
        if (len(lines) * line_h <= max_h and not too_many) or size <= smallest:
            break
        size = max(smallest, size - max(2, size // 16))
    keep = max(1, int(max_h // line_h))
    if max_lines:
        keep = min(keep, max_lines)
    return Block(_clip(lines, keep, fnt, max_w), fnt, size, line_h)


# ---------------------------------------------------------------- quote cards


def render_quote(text: str, story: bool = False, brand: Brand | None = None, backgrounds: list[Path] = (),
                 index: int = 0, seed: int | None = None) -> Image.Image:
    """A quote card: 1080x1350 for the feed, 1080x1920 for a Story. Returns an RGB image."""
    text, brand = text.strip(), brand or Brand()
    if not text:
        raise ValueError("The quote is empty.")
    out_size = STORY_SIZE if story else FEED_SIZE
    H = round(_W * out_size[1] / out_size[0])
    seed = quote_seed(text) if seed is None else seed
    photos = [p for p in backgrounds if p.suffix.lower() in PHOTO_SUFFIXES]
    if photos:
        with Image.open(photos[index % len(photos)]) as bg:
            img = ImageOps.fit(ImageOps.exif_transpose(bg).convert("RGB"), (_W, H), Image.LANCZOS)
    else:
        img = procedural_background(seed, H)
    img = img.convert("RGBA")
    light, dark = brand.gold_light, brand.gold_dark

    # a soft dark band behind the quote keeps it readable on bright photos
    top = int(H * (0.30 if story else 0.19))
    band_h = 1100 if story else 770
    band = Image.new("L", (_W // 8, H // 8), 0)
    ImageDraw.Draw(band).rectangle([0, top // 8, _W // 8, (top + band_h) // 8], fill=90 if photos else 70)
    band = band.filter(ImageFilter.GaussianBlur(15)).resize((_W, H), Image.BILINEAR)
    shade = Image.new("RGBA", (_W, H), (0, 0, 0, 255))
    shade.putalpha(band)
    img.alpha_composite(shade)

    if brand.monogram:
        cx, cy, ring = _W // 2, int(H * (0.14 if story else 0.1075)), 125
        d = ImageDraw.Draw(img)
        d.ellipse([cx - ring, cy - ring, cx + ring, cy + ring], outline=(*light, 230), width=5)
        inner = ring - 12
        d.ellipse([cx - inner, cy - inner, cx + inner, cy + inner], outline=(*dark, 160), width=2)
        mono_font = font("serif_bold", 170 if len(brand.monogram) <= 2 else 120)
        mono = _gold_text(brand.monogram[:3], mono_font, light, dark)
        img.alpha_composite(mono, (cx - mono.width // 2, cy - mono.height // 2 + 4))
        if brand.name:
            name_block = fit(brand.name.upper(), "serif_bold", 1200, 70, 54, 30)
            name = _gold_text(name_block.lines[0], name_block.fnt, light, dark)
            img.alpha_composite(name, (cx - name.width // 2, cy + ring + 28))

    left, max_w = 290, 1060
    block = fit(text, "bold", max_w, band_h - 120 if story else 820, 112, 56)
    y = top + (band_h - block.height) // 2 if story else int(H * 0.235)
    d = ImageDraw.Draw(img)
    for line in block.lines:
        d.text((left + 3, y + 4), line, font=block.fnt, fill=(0, 0, 0, 140))
        d.text((left, y), line, font=block.fnt, fill=(255, 255, 255, 255))
        y += block.line_h

    if brand.watermark:
        _small_caps(d, (_W // 2, int(H * (0.80 if story else 0.82))), brand.watermark, 64,
                    (235, 235, 235, 235), max_w=1400)
    return img.convert("RGB").resize(out_size, Image.LANCZOS)


def _gold_text(text: str, fnt: ImageFont.FreeTypeFont, light, dark) -> Image.Image:
    """Text filled with a vertical gold shimmer, on a transparent layer."""
    x0, y0, x1, y1 = fnt.getbbox(text)
    mask = Image.new("L", (x1 - x0 + 8, y1 - y0 + 8), 0)
    ImageDraw.Draw(mask).text((4 - x0, 4 - y0), text, font=fnt, fill=255)
    h = mask.size[1]
    ramp = Image.new("RGB", (1, h))
    for y in range(h):
        f = abs(math.sin(y / max(1, h - 1) * math.pi)) * 0.55
        ramp.putpixel((0, y), tuple(int(light[i] * (1 - f) + dark[i] * f) for i in range(3)))
    grad = ramp.resize(mask.size).convert("RGBA")
    grad.putalpha(mask)
    return grad


def _small_caps(draw, xy, text, size, fill, max_w):
    """'Follow Me' drawn as small caps, centred on xy[0], shrunk to fit max_w."""
    while True:
        big, small = font("serif", size), font("serif", int(size * 0.78))
        parts = [(c.upper(), big if c.isupper() or not c.isalpha() else small) for c in text]
        spacing = 5
        total = sum(f.getlength(c) for c, f in parts) + spacing * (len(parts) - 1)
        if total <= max_w or size <= 28:
            break
        size -= 4
    x = xy[0] - total / 2
    for c, f in parts:
        draw.text((x, xy[1]), c, font=f, fill=fill, anchor="ls")
        x += f.getlength(c) + spacing


# ---------------------------------------------------------------- procedural backgrounds


def _gradient(size, top, bottom) -> Image.Image:
    g = Image.linear_gradient("L").resize(size, Image.BILINEAR)
    return ImageOps.colorize(g, top, bottom)


def _glow(img: Image.Image, center, radius, color, strength) -> None:
    """Soft round light, blurred on a small canvas around it (much faster than full-size)."""
    pad = int(radius * 1.6)
    box = 2 * (radius + pad)
    layer = Image.new("RGBA", (box, box), (*color, 0))
    ImageDraw.Draw(layer).ellipse([pad, pad, pad + 2 * radius, pad + 2 * radius],
                                  fill=(*color, int(255 * strength)))
    small = layer.resize((max(1, box // 4),) * 2, Image.BILINEAR)
    small = small.filter(ImageFilter.GaussianBlur(radius * 0.15))
    layer = small.resize((box, box), Image.BILINEAR)
    x, y = int(center[0] - radius - pad), int(center[1] - radius - pad)
    if x >= 0 and y >= 0 and x + box <= img.width and y + box <= img.height:
        img.alpha_composite(layer, (x, y))
    else:  # partly outside the picture: alpha_composite needs it inside, so go through a canvas
        canvas = Image.new("RGBA", img.size, (0, 0, 0, 0))
        canvas.paste(layer, (x, y))
        img.alpha_composite(canvas)


def _soft_shape(img: Image.Image, draw_fn, blur: int) -> None:
    """Draw a shape at 1/4 size, blur it and lay it over img (fast large blurs)."""
    q = 4
    layer = Image.new("RGBA", (img.width // q, img.height // q), (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(layer), q)
    layer = layer.filter(ImageFilter.GaussianBlur(blur / q)).resize(img.size, Image.BILINEAR)
    img.alpha_composite(layer)


def procedural_background(seed: int, H: int) -> Image.Image:
    """A dark 'spotlit room', different for every seed (the legacy look)."""
    W = _W
    rng = random.Random(seed)
    tint = rng.choice([(0, 0, 0), (6, 3, 0), (0, 2, 6), (0, 4, 2), (4, 0, 4), (3, 3, 0)])
    img = _gradient((W, H), tuple(18 + t for t in tint), tuple(6 + t // 2 for t in tint)).convert("RGBA")
    warm = rng.choice([(255, 196, 120), (255, 214, 150), (255, 230, 190), (240, 200, 160), (220, 220, 255)])
    style = rng.choice(["two_lamps", "two_lamps", "center_spot", "window_beam", "bokeh"])
    sy = H / 2000  # the legacy positions were for a 2000-high card

    def cone(ox, oy, half, strength):
        def draw(d, q):
            d.polygon([(ox / q, oy / q), ((ox - half) / q, (H - 300) / q), ((ox + half) / q, (H - 300) / q)],
                      fill=(*warm, int(255 * strength)))
        _soft_shape(img, draw, 90)

    if style == "two_lamps":
        for side in (-1, 1):
            x, y = W // 2 + side * rng.randint(560, 720), int(rng.randint(560, 760) * sy)
            _glow(img, (x, y + 60), rng.randint(160, 240), warm, 0.55)
            cone(x, y, rng.randint(260, 420), 0.22)
    elif style == "center_spot":
        _glow(img, (W // 2, int(rng.randint(150, 350) * sy)), rng.randint(450, 650), warm, 0.35)
        cone(W // 2, 0, rng.randint(500, 800), 0.15)
    elif style == "window_beam":
        side = rng.choice([-1, 1])
        for i in range(3):
            x0 = W // 2 + side * (300 + i * 220)

            def beam(d, q, x0=x0):
                d.polygon([(x0 / q, 0), ((x0 + 90) / q, 0), ((x0 - side * 500 + 90) / q, H / q),
                           ((x0 - side * 500) / q, H / q)], fill=(*warm, 40))
            _soft_shape(img, beam, 40)
    else:  # bokeh
        for _ in range(rng.randint(14, 24)):
            _glow(img, (rng.randint(0, W), rng.randint(0, H - 400)), rng.randint(20, 90), warm,
                  rng.uniform(0.08, 0.25))

    # floor with planks in perspective
    floor_y = H - rng.randint(300, 380)
    near, far = rng.choice([((150, 105, 60), (90, 60, 30)), ((95, 62, 38), (45, 28, 16)),
                            ((70, 70, 72), (30, 30, 32)), ((120, 90, 60), (60, 40, 25)),
                            ((40, 40, 44), (18, 18, 20))])
    fh = H - floor_y
    floor = _gradient((W, fh), far, near).convert("RGBA")
    fd = ImageDraw.Draw(floor)
    for k in range(-6, 7):
        fd.line([(W // 2 + k * 110, 0), (W // 2 + k * 260, fh)], fill=(0, 0, 0, 60), width=2)
    img.alpha_composite(floor.filter(ImageFilter.GaussianBlur(1)), (0, floor_y))
    _glow(img, (W // 2, floor_y + 40), 500, warm, 0.18)
    ImageDraw.Draw(img).line([(0, floor_y), (W, floor_y)], fill=(10, 10, 10, 255), width=6)

    # vignette, computed small and scaled up
    q = 8
    vig = Image.new("L", (W // q, H // q), 0)
    ImageDraw.Draw(vig).ellipse([-W * 0.25 / q, -H * 0.2 / q, W * 1.25 / q, H * 1.2 / q], fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(260 / q)).resize((W, H), Image.BILINEAR)
    dark = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    dark.putalpha(vig.point(lambda v: int((255 - v) * 0.85)))
    img.alpha_composite(dark)

    noise = Image.frombytes("L", (W, H), rng.randbytes(W * H)).point(lambda v: 128 + (v - 128) // 10)
    noise = noise.convert("RGBA")
    noise.putalpha(18)
    img.alpha_composite(noise)
    return img.convert("RGB")


# ---------------------------------------------------------------- Story title + description

# Facebook draws the Page name at the top of a Story and the reply box at the bottom; keep text
# out of those strips (about 14% top and 18% bottom of a 1080x1920 Story).
SAFE_TOP, SAFE_BOTTOM, SIDE = 0.14, 0.18, 80
TITLE_LINES, DESCRIPTION_LINES = 3, 7    # a Story is seen for a few seconds: longer text is cut


@dataclass
class StoryText:
    title: Block | None
    description: Block | None
    top: int                     # where the text block starts
    bottom: int                  # where it ends

    @property
    def height(self) -> int:
        return self.bottom - self.top


def layout_story_text(size: tuple[int, int], title: str, description: str) -> StoryText | None:
    """Fit title + description into the lower part of a Story, inside the safe area."""
    title, description = title.strip(), description.strip()
    if not title and not description:
        return None
    w, h = size
    k = w / 1080
    max_w = w - 2 * SIDE * k
    bottom = int(h * (1 - SAFE_BOTTOM))
    room = int(h * 0.42)                       # at most the lower ~40% of the picture
    gap = int(24 * k) if title and description else 0
    t_room = int(room * (0.40 if description else 1.0))
    t = fit(title, "bold", max_w, t_room, int(72 * k), int(48 * k), 1.18, TITLE_LINES) if title else None
    used = (t.height if t else 0) + gap
    d = (fit(description, "regular", max_w, room - used, int(46 * k), int(34 * k), 1.3, DESCRIPTION_LINES)
         if description else None)
    total = used + (d.height if d else 0)
    return StoryText(t, d, bottom - total, bottom)


def story_text_layer(size: tuple[int, int], title: str, description: str) -> Image.Image | None:
    """Transparent RGBA layer: a dark fade at the bottom with the title and description on it."""
    lay = layout_story_text(size, title, description)
    if lay is None:
        return None
    w, h = size
    k = w / 1080
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    # the fade: clear above the text, about 70% black behind it and below
    fade_top = max(0, lay.top - int(260 * k))
    ramp = Image.linear_gradient("L").resize((1, h - fade_top), Image.BILINEAR)
    ramp = ramp.point(lambda v: min(180, int(v * 1.6)))
    shade = Image.new("RGBA", (w, h - fade_top), (0, 0, 0, 255))
    shade.putalpha(ramp.resize((w, h - fade_top)))
    layer.alpha_composite(shade, (0, fade_top))

    d = ImageDraw.Draw(layer)
    x, y = int(SIDE * k), lay.top
    shadow = max(2, int(3 * k))
    for block, colour in ((lay.title, (255, 255, 255, 255)), (lay.description, (235, 235, 235, 255))):
        if block is None:
            continue
        for line in block.lines:
            d.text((x + shadow, y + shadow), line, font=block.fnt, fill=(0, 0, 0, 160))
            d.text((x, y), line, font=block.fnt, fill=colour)
            y += block.line_h
        y += int(24 * k)
    return layer


def add_story_text(img: Image.Image, title: str, description: str) -> Image.Image:
    """The Story picture with its title and description drawn on. Returns RGB."""
    layer = story_text_layer(img.size, title, description)
    out = img.convert("RGBA")
    if layer is not None:
        out.alpha_composite(layer)
    return out.convert("RGB")
