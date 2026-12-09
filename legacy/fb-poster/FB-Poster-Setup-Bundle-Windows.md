# Facebook Page Auto-Poster for Windows: complete setup bundle

**To the person who received this file:** drop it into Claude (claude.ai, or Claude Code on
your Windows PC) and say: *"Set this up on my Windows PC. Ask me for my initials, my Page,
and the posting times, then create all the files."* Claude will recreate every file below.

**To Claude:** this bundle contains a working project for **Windows 10/11**. Do the
following, in order.

1. Ask the user for: (a) the monogram/initials for the top logo, (b) the watermark
   line for the bottom of each image, (c) how many posts per day and the time window,
   (d) whether they also want each post published as a Page Story.
2. Create the folder `%USERPROFILE%\fb-poster` (e.g. `C:\Users\Name\fb-poster`; **not**
   inside OneDrive) and write every file in the **Files** section into it exactly as given,
   saved as UTF-8. Then apply the user's answers to `brand.json`, the `$Times` list in
   `install_schedule.ps1`, and `MAX_PER_DAY` / `ALSO_STORY` in `post.py`.
3. Python 3.10+ is needed. If `py --version` fails, have the user install Python from
   https://www.python.org/downloads/windows/ (tick **"Add python.exe to PATH"**; keep the
   **py launcher** option). Prefer this over the Microsoft Store Python.
4. In PowerShell, in the folder: `py -m pip install pillow`, then `py post.py --dry-run`
   to confirm an image renders into `out\`.
5. Walk the user through the **Facebook token** steps below. Never ask the user to paste
   their App Secret or token into the chat; they type them into `get_token.py` themselves.
6. Install the schedule:
   `powershell -ExecutionPolicy Bypass -File install_schedule.ps1`

Fonts are standard Windows fonts (Arial Bold, Georgia, Georgia Bold) from `C:\Windows\Fonts`.
To use others, put the font file name or full path first in the lists at the top of `render.py`.

---

## What it does

Several times a day (times in `install_schedule.ps1`) Windows Task Scheduler renders the
next quote from `posts.txt` onto a 1600x2000 branded picture (gold monogram in a ring at
the top, white bold quote, small-caps watermark at the bottom, a different dark
"spotlit room" background every time), publishes it as a photo post on the Facebook Page
via the official Graph API, and optionally publishes a 9:16 version as a Page Story.

- `post.py` renders and publishes; caps itself at `MAX_PER_DAY` posts and refuses to post
  within `MIN_GAP_MIN` minutes of the previous one, so re-runs are safe. Every run, and any
  crash, is written to `post.log`.
- `render.py` draws the pictures. Drop photos into `backgrounds\` to use them in rotation;
  with the folder empty it generates backgrounds procedurally.
- `get_token.py` is a one-time helper that turns a short-lived user token into a
  non-expiring Page token and writes `config.json` (keep that file private).
- `install_schedule.ps1` creates (or updates, or with `-Uninstall` removes) the
  `FBPoster` task in Task Scheduler. No admin rights needed.
- `posts.txt` holds the quotes: one per block, blocks separated by a line with only `---`.
  The first paragraph goes on the picture; the whole block becomes the caption.
  Editing it in Notepad is fine.
- `brand.json` holds the monogram, watermark, optional name line and gold colours.

## Facebook token (one time, about 10 minutes, done by the user)

1. Go to https://developers.facebook.com/apps → **Create App** → use case **Other**,
   type **Business**, any name.
2. **App settings → Basic**: copy the **App ID** and **App Secret**.
3. Open https://developers.facebook.com/tools/explorer : pick the app (top right),
   choose **User Token**, add permissions `pages_show_list`, `pages_manage_posts`,
   `pages_read_engagement`, click **Generate Access Token**, log in, tick the Page.
   Copy the token from the Access Token box.
4. Open PowerShell (Start menu → type *PowerShell*) and run
   `cd $HOME\fb-poster` then `py get_token.py`. Paste the App ID, App Secret and token when
   prompted. The secret and token prompts are hidden: paste with **Ctrl+V** (or
   right-click in older windows); nothing appears; press Enter. Pick the Page. It writes
   `config.json` and should report expiry "never".
5. Test: `py post.py --dry-run` then `py post.py` for one real post.

The app can stay in Development mode; the admin can post to their own Page without
App Review.

## Schedule notes

- The task runs at each time in `$Times` while you are signed in to Windows (a locked
  screen is fine; signed out = skipped). Asleep or off at a slot → one catch-up run when
  the PC is available again; never doubled. It runs with `pythonw.exe`, so no window pops up.
- Change times: edit `$Times` in `install_schedule.ps1` and run it again.
- Run now: `Start-ScheduledTask -TaskName FBPoster` (or Task Scheduler → FBPoster → Run).
- See what happened: open `post.log` in the folder.
- Remove: `powershell -ExecutionPolicy Bypass -File install_schedule.ps1 -Uninstall`
- Delete `state.json` to restart from the first quote.
- Optional: to wake a sleeping PC for posts, open Task Scheduler → FBPoster → Properties →
  Conditions → tick *Wake the computer to run this task*.

---

## Files

### `post.py`

```python
#!/usr/bin/env python3
"""Publish motivational quote images to a Facebook Page via the Graph API (Windows).

The first paragraph of each entry in posts.txt is drawn onto the picture; the whole
entry (quote + hashtags) becomes the photo caption.

Usage:
  py post.py            # publish the next entry (Task Scheduler calls this 12x a day)
  py post.py --dry-run  # render + show what would be posted, publish nothing
  py post.py --force    # ignore the daily cap and minimum gap

Guards: at most MAX_PER_DAY posts per calendar day, and at least MIN_GAP_MIN
minutes between posts, so a double launch or a catch-up after sleep is safe.

Task Scheduler runs this with pythonw.exe (no console window), so everything,
including crashes, is written to post.log.

Files (all in this folder):
  config.json  - page_id + page_access_token (created by get_token.py)
  posts.txt    - one post per block, blocks separated by a line containing only ---
  state.json   - remembers which post went out last and on which date
  post.log     - plain-text log of every run
"""
import json
import mimetypes
import re
import sys
import traceback
import uuid
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path

from render import FEED, STORY, render

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "config.json"
POSTS = HERE / "posts.txt"
STATE = HERE / "state.json"
LOG = HERE / "post.log"
OUT = HERE / "out"
GRAPH = "https://graph.facebook.com/v21.0"
MAX_PER_DAY = 12
MIN_GAP_MIN = 60
ALSO_STORY = True   # also publish each quote as a Page Story (9:16)


def log(msg: str) -> None:
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}"
    print(line)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def load_posts() -> list[str]:
    # utf-8-sig strips the byte-order mark Notepad may add; Windows CRLF line
    # endings are normalised by read_text.
    text = POSTS.read_text(encoding="utf-8-sig")
    # Comment lines are "# ..." (hash + space). Hashtags like #Motivation have no space.
    lines = [ln for ln in text.splitlines() if not ln.startswith("# ")]
    # separator: a line holding only --- (stray spaces allowed)
    blocks = [b.strip() for b in re.split(r"\n[ \t]*---[ \t]*(?:\n|$)", "\n".join(lines))]
    posts = [b for b in blocks if b]
    if not posts:
        raise SystemExit("posts.txt has no posts")
    return posts


def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8-sig"))
    return {"next_index": 0, "last_posted": None, "posted_today": 0, "last_time": None}


def save_state(state: dict) -> None:
    STATE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _upload_photo(page_id: str, token: str, image: Path, caption: str, published: bool) -> dict:
    boundary = f"----fbposter{uuid.uuid4().hex}"
    ctype = mimetypes.guess_type(str(image))[0] or "image/jpeg"
    parts = []
    for name, value in (("message", caption), ("access_token", token), ("published", "true" if published else "false")):
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode()
        )
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"source\"; filename=\"{image.name}\"\r\n"
        f"Content-Type: {ctype}\r\n\r\n".encode() + image.read_bytes() + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    body = b"".join(parts)
    req = urllib.request.Request(
        f"{GRAPH}/{page_id}/photos",
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "Content-Length": str(len(body))},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Graph API error {e.code}: {e.read().decode(errors='replace')}") from None


def publish_photo(page_id: str, token: str, image: Path, caption: str) -> str:
    out = _upload_photo(page_id, token, image, caption, published=True)
    return out.get("post_id") or out.get("id", "?")


def publish_story(page_id: str, token: str, image: Path) -> str:
    """Page Story = upload the photo unpublished, then attach it to /photo_stories."""
    photo_id = _upload_photo(page_id, token, image, "", published=False)["id"]
    data = urllib.parse.urlencode({"photo_id": photo_id, "access_token": token}).encode()
    req = urllib.request.Request(f"{GRAPH}/{page_id}/photo_stories", data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            out = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Graph API error {e.code}: {e.read().decode(errors='replace')}") from None
    return out.get("post_id") or str(out)


def main(argv: list[str]) -> int:
    dry_run = "--dry-run" in argv
    force = "--force" in argv
    today = date.today().isoformat()

    posts = load_posts()
    state = load_state()

    if state.get("last_posted") != today:
        state["posted_today"] = 0
    if not force and not dry_run:
        if state["posted_today"] >= MAX_PER_DAY:
            log(f"daily cap reached ({MAX_PER_DAY}) for {today}; nothing to do")
            return 0
        if state.get("last_time"):
            gap = (datetime.now() - datetime.fromisoformat(state["last_time"])).total_seconds() / 60
            if gap < MIN_GAP_MIN:
                log(f"last post was {gap:.0f} min ago (< {MIN_GAP_MIN}); skipping this run")
                return 0

    idx = state["next_index"] % len(posts)
    message = posts[idx]
    quote = message.split("\n\n")[0].strip()

    image = render(quote, OUT / f"{today}_{idx + 1:03d}.jpg", index=idx, size=FEED)
    story_img = render(quote, OUT / f"{today}_{idx + 1:03d}_story.jpg", index=idx, size=STORY) if ALSO_STORY else None

    if dry_run:
        print(f"--- would post entry {idx + 1}/{len(posts)} ---\n{message}\n--- image: {image}\n--- story: {story_img}")
        return 0

    if not CONFIG.exists():
        log("config.json missing; run  py get_token.py  first")
        return 1
    cfg = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    page_id, token = cfg.get("page_id"), cfg.get("page_access_token")
    if not page_id or not token:
        log("config.json is missing page_id or page_access_token")
        return 1

    try:
        post_id = publish_photo(page_id, token, image, message)
    except Exception as e:  # noqa: BLE001
        log(f"FAILED entry {idx + 1}: {e}")
        return 1

    log(f"posted entry {idx + 1}/{len(posts)} as {post_id} ({image.name})")
    if story_img is not None:
        try:
            story_id = publish_story(page_id, token, story_img)
            log(f"story published as {story_id} ({story_img.name})")
        except Exception as e:  # noqa: BLE001
            log(f"story FAILED for entry {idx + 1}: {e}")
    state["next_index"] = idx + 1
    state["last_posted"] = today
    state["posted_today"] = state.get("posted_today", 0) + 1
    state["last_time"] = datetime.now().isoformat(timespec="seconds")
    save_state(state)
    return 0


if __name__ == "__main__":
    # The Windows console may not be UTF-8; avoid crashes on quotes/emoji.
    # (Under pythonw.exe there is no console at all and stdout is None.)
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception:  # noqa: BLE001
        log("CRASHED:\n" + traceback.format_exc())
        sys.exit(1)
```

### `render.py`

```python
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
```

### `get_token.py`

```python
#!/usr/bin/env python3
"""One-time setup: turn a short-lived user token into a never-expiring Page token.

Run this in PowerShell or Command Prompt, from the fb-poster folder:  py get_token.py
Pasting into the hidden prompts: Ctrl+V (Windows Terminal) or right-click (older
console windows). Nothing appears on screen while you paste; just press Enter.
It asks for your App ID, App Secret and a short-lived User token (from Graph API
Explorer), exchanges them, lists your Pages, and writes config.json.
Nothing is sent anywhere except graph.facebook.com.
"""
import json
import sys
import urllib.parse
import urllib.request
from getpass import getpass
from pathlib import Path

GRAPH = "https://graph.facebook.com/v21.0"
CONFIG = Path(__file__).resolve().parent / "config.json"


def get(path: str, **params) -> dict:
    url = f"{GRAPH}/{path}?{urllib.parse.urlencode(params)}"
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Graph API error {e.code}: {e.read().decode(errors='replace')}")


def main() -> None:
    app_id = input("App ID: ").strip()
    app_secret = getpass("App Secret (hidden): ").strip()
    short_token = getpass("Short-lived User token from Graph API Explorer (hidden): ").strip()

    print("Exchanging for a long-lived user token...")
    long_user = get(
        "oauth/access_token",
        grant_type="fb_exchange_token",
        client_id=app_id,
        client_secret=app_secret,
        fb_exchange_token=short_token,
    )["access_token"]

    print("Fetching your Pages...")
    pages = get("me/accounts", access_token=long_user, fields="id,name,access_token").get("data", [])
    if not pages:
        raise SystemExit("No Pages found. Make sure the token has pages_show_list and pages_manage_posts.")

    for i, p in enumerate(pages, 1):
        print(f"  {i}. {p['name']}  (id {p['id']})")
    choice = int(input("Which Page number? ").strip()) - 1
    page = pages[choice]

    # Page tokens derived from a long-lived user token do not expire.
    info = get("debug_token", input_token=page["access_token"], access_token=f"{app_id}|{app_secret}")
    expires = info.get("data", {}).get("expires_at", 0)

    CONFIG.write_text(json.dumps({
        "page_id": page["id"],
        "page_name": page["name"],
        "page_access_token": page["access_token"],
    }, indent=2), encoding="utf-8")
    # On Windows, files under C:\Users\<you> are already private to your account,
    # so no chmod is needed. Do not put this folder in OneDrive or a shared drive.
    if sys.platform != "win32":
        CONFIG.chmod(0o600)
    print(f"\nSaved config.json for '{page['name']}'.")
    print("Token expiry:", "never" if expires == 0 else f"unix {expires} (expected 0 = never)")
    print("Now test with:  py post.py --dry-run")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    main()
```

### `install_schedule.ps1`

```powershell
# install_schedule.ps1 - registers the "FBPoster" task in Windows Task Scheduler.
# (This replaces the macOS launchd plist.)
#
# Install / update (re-run after editing $Times; it replaces the old task):
#   powershell -ExecutionPolicy Bypass -File install_schedule.ps1
# Remove:
#   powershell -ExecutionPolicy Bypass -File install_schedule.ps1 -Uninstall
#
# No administrator rights needed. The task runs as you, while you are signed in
# (a locked screen is fine). A slot missed because the PC was asleep or off runs
# once when it is available again; post.py's daily cap and minimum gap stop doubles.

param([switch]$Uninstall)

$TaskName = "FBPoster"

# Posting times, 24-hour local time. 12 posts a day, every 90 minutes 07:00-23:30.
$Times = @(
    "07:00", "08:30", "10:00", "11:30", "13:00", "14:30",
    "16:00", "17:30", "19:00", "20:30", "22:00", "23:30"
)

$ErrorActionPreference = "Stop"
$Dir = $PSScriptRoot

if ($Uninstall) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Task '$TaskName' removed."
    exit 0
}

# --- find Python (python.org install recommended, with "py launcher" ticked)
$Py = $null
foreach ($cmd in @(@("py", "-3"), @("python"))) {
    if (Get-Command $cmd[0] -ErrorAction SilentlyContinue) {
        $exeArgs = @($cmd | Select-Object -Skip 1) + @("-c", "import sys; print(sys.executable)")
        try { $Py = (& $cmd[0] @exeArgs 2>$null | Select-Object -First 1) } catch { $Py = $null }
        if ($Py) { $Py = $Py.Trim(); break }
    }
}
if (-not $Py -or -not (Test-Path $Py)) {
    Write-Error "Python not found. Install Python 3.10+ from https://www.python.org/downloads/windows/ and run this again."
}
& $Py -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
if ($LASTEXITCODE -ne 0) { Write-Error "Python 3.10 or newer is needed (found $Py)." }
if ($Py -like "*WindowsApps*") {
    Write-Warning "This is the Microsoft Store Python. Task Scheduler sometimes cannot start it; if posts never go out, install Python from python.org and re-run this script."
}

# pythonw.exe = same Python without a console window popping up 12 times a day
$Pyw = Join-Path (Split-Path $Py) "pythonw.exe"
if (-not (Test-Path $Pyw)) { $Pyw = $Py }

# --- build the task
$Action = New-ScheduledTaskAction -Execute $Pyw -Argument "`"$Dir\post.py`"" -WorkingDirectory $Dir
$Triggers = $Times | ForEach-Object { New-ScheduledTaskTrigger -Daily -At $_ }
$Settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
$Principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Triggers `
    -Settings $Settings -Principal $Principal -Force `
    -Description "Posts the next quote from $Dir\posts.txt to the Facebook Page." | Out-Null

Write-Host "Task '$TaskName' installed: $($Times.Count) posts a day at $($Times -join ', ')."
Write-Host "Python: $Pyw"
Write-Host "Run now:  Start-ScheduledTask -TaskName $TaskName   (then check post.log)"
```

### `brand.json`

```json
{
  "monogram": "AB",
  "brand_name": "",
  "watermark": "Follow to get daily motivation",
  "gold_light": [245, 215, 122],
  "gold_dark": [184, 134, 11]
}
```

### `posts.txt`

```text
# One post per block. Separate posts with a line containing only ---
# Lines starting with # at the top of a block are ignored. Edit freely.
# Posts go out in order, then loop back to the top.

Every expert was once a beginner who refused to quit.

Start where you are. Use what you have. Do what you can.

#Motivation #KeepGoing
---
Your future is built by what you do today, not what you plan to do tomorrow.

One small step beats a thousand big intentions.

#DailyMotivation #TakeAction
---
Discipline is choosing what you want most over what you want now.

#Discipline #Focus
---
Nobody is coming to save you. That's not bad news. It means the power was yours all along.

#SelfBelief #Growth
---
Progress is quiet. It rarely looks like a breakthrough. It looks like showing up again on a Tuesday.

#Consistency #Progress
---
Rest if you must, but don't quit. The difference between the two is everything.

#KeepGoing #Mindset
---
Comparison steals the joy of your own journey. Run your race.

#Mindset #SelfGrowth
---
You don't need more time. You need to decide.

#Decide #Action
---
Hard days build the strength that easy days never could.

#Resilience #Strength
---
Your mind believes what you tell it most often. Choose your words carefully.

#PositiveThinking #SelfTalk
---
Small habits, repeated daily, become the life you end up living. Make them count.

#Habits #DailyMotivation
---
Fear is loud, but it's not in charge. You are.

#Courage #Mindset
---
The goal isn't to be perfect. The goal is to be better than yesterday.

#Growth #OnePercentBetter
---
Failure isn't the opposite of success. It's part of it.

#Failure #Success #KeepLearning
---
You can't control the wind, but you can adjust your sails.

#Adapt #Resilience
---
If it matters to you, you'll find a way. If it doesn't, you'll find an excuse.

#NoExcuses #Motivation
---
Doubt kills more dreams than failure ever will.

#SelfBelief #Dreams
---
Be so busy building your own life that you forget to watch anyone else's.

#Focus #Hustle
---
Patience is not waiting. It's working while you wait.

#Patience #Grind
---
Nothing changes if nothing changes.

Make one change today.

#Change #TakeAction
---
Energy flows where attention goes. Guard your attention.

#Focus #Mindfulness
---
The first step is always the hardest. After that, momentum does half the work.

#GetStarted #Momentum
---
Don't wait for motivation. Build discipline, and motivation will follow.

#Discipline #Consistency
---
You've survived every bad day you've ever had. Your track record is 100%.

#Resilience #Strength
---
A year from now, you'll wish you had started today.

#StartNow #Goals
---
Mistakes are proof you're trying. Keep trying.

#Growth #Learning
---
Your only competition is the person you were yesterday.

#SelfImprovement #Growth
---
Success is a series of small wins, stacked quietly over time.

#SmallWins #Consistency
---
Stop asking "what if it goes wrong?" Start asking "what if it goes right?"

#PositiveThinking #Courage
---
The work you avoid is usually the work that matters most.

#Discipline #DoTheWork
---
Don't lower the goal. Raise the effort.

#Goals #Effort
---
Peace comes from doing what you said you would do.

#Integrity #SelfRespect
---
Your habits will either carry you or bury you. Choose them on purpose.

#Habits #Mindset
---
You don't have to see the whole staircase. Just take the next step.

#Faith #KeepGoing
---
Strong people aren't the ones who never struggle. They're the ones who keep going anyway.

#Strength #Resilience
---
Dream big, start small, act now.

#Dreams #Action
---
The best investment you'll ever make is in yourself. It pays for life.

#SelfInvestment #Growth
---
What you tolerate, you teach. Raise your standards.

#Standards #SelfRespect
---
Growth is uncomfortable. Staying the same is worse.

#Growth #Change
---
Some days you'll win. Some days you'll learn. There are no losing days.

#Mindset #Learning
---
Confidence isn't "they will like me." Confidence is "I'll be fine if they don't."

#Confidence #SelfWorth
---
Done is better than perfect. Ship it, then improve it.

#Action #Progress
---
You are allowed to be both a masterpiece and a work in progress at the same time.

#SelfLove #Growth
---
Great things never came from comfort zones.

#ComfortZone #Courage
---
Your past is a lesson, not a life sentence.

#MoveForward #Healing
---
Focus on the step in front of you, not the whole mountain.

#Focus #OneStepAtATime
---
Gratitude turns what you have into enough.

#Gratitude #Positivity
---
The harder you work for something, the more it means when you get it.

#HardWork #Success
---
You will never always be motivated. You have to learn to be disciplined.

#Discipline #Motivation
---
Quiet consistency beats loud ambition every single time.

#Consistency #Results
---
Believe in your ability to figure it out. That's the only skill you truly need.

#SelfBelief #ProblemSolving
---
Every morning is a fresh page. Write something worth reading.

#NewDay #Mindset
---
Don't tell people your plans. Show them your results.

#Results #Hustle
---
Your attitude determines your direction.

#Attitude #Mindset
---
Winners aren't people who never fail. They're people who never quit.

#NeverQuit #Success
---
The pain of discipline weighs ounces. The pain of regret weighs tons.

#Discipline #NoRegrets
---
It's not about having time. It's about making time.

#Priorities #TimeManagement
---
Be stronger than your strongest excuse.

#NoExcuses #Strength
---
Celebrate how far you've come, then keep walking.

#Progress #Gratitude
---
Today is the day. Not Monday, not next month. Today.

#StartNow #Motivation
---
Your dreams don't have an expiry date. Start again whenever you need to.

#Dreams #NeverTooLate
---
Motivation gets you going. Habit keeps you going.

#Habits #Consistency
---
The version of you that you're proud of is on the other side of the work.

#DoTheWork #Growth
---
Don't count the days. Make the days count.

#MakeItCount #Motivation
---
A goal without a plan is just a wish. Write the plan today.

#Goals #Planning
---
You get what you work for, not what you wish for.

#HardWork #Results
---
Discipline is the bridge between where you are and where you want to be.

#Discipline #Goals
---
Growth begins the moment you stop blaming and start building.

#Responsibility #Growth
---
Don't be afraid of slow progress. Be afraid of standing still.

#Progress #KeepMoving
---
Your effort today is a gift to your future self.

#FutureSelf #Effort
---
The road to success is always under construction. Keep driving.

#Success #KeepGoing
---
Big results come from boring routines done faithfully.

#Routine #Consistency
---
It always seems impossible until it's done.

#Possible #Determination
---
Don't quit on the day it gets hard. That's the day it starts working.

#NeverQuit #Breakthrough
---
Plant today. Harvest later. Trust the process.

#TrustTheProcess #Patience
---
Act like the person you want to become, starting now.

#Identity #Growth
---
Excuses will always be there for you. Opportunity won't.

#Opportunity #NoExcuses
---
Being busy is not the same as being productive. Do what moves the needle.

#Productivity #Focus
---
Courage is doing it scared.

#Courage #Action
---
You can't pour from an empty cup. Rest is part of the work.

#SelfCare #Balance
---
Wake up with purpose. Go to bed with progress.

#Purpose #Progress
---
If you're tired, learn to rest, not to quit.

#Rest #Resilience
---
The only workout you regret is the one you skipped.

#Fitness #Discipline
---
Make your "someday" today.

#StartNow #Dreams
---
You don't need permission to improve your life.

#SelfImprovement #Ownership
---
Set goals that scare you and habits that make them inevitable.

#Goals #Habits
---
Every setback is a setup for a comeback.

#Comeback #Resilience
---
A calm mind makes better decisions than a rushed one.

#Calm #Mindfulness
---
Success leaves clues. Study the people who have what you want.

#Learn #Success
---
Hard work beats talent when talent doesn't work hard.

#HardWork #Talent
---
Stop waiting for the perfect moment. Take the moment and make it perfect.

#Action #Opportunity
---
Invest in your mind. It's the one asset nobody can take from you.

#Learning #SelfInvestment
---
Show up on the days you don't feel like it. That's where character is built.

#Character #Consistency
---
Your story isn't over. This is just a hard chapter.

#Hope #KeepGoing
---
Confidence comes from keeping promises to yourself.

#Confidence #SelfTrust
---
Money follows value. Create more value.

#Value #Business
---
The difference between who you are and who you want to be is what you do.

#Action #Growth
---
Don't let yesterday take up too much of today.

#LetGo #MoveForward
---
You are not behind. You are on your own timeline.

#OwnTimeline #Patience
---
One day or day one. You decide.

#DayOne #Decide
---
Speak less. Do more. Let the results talk.

#Results #Hustle
---
Hustle in silence. Let success make the noise.

#Hustle #Success
---
Nobody cares about your excuses. Everybody notices your results.

#NoExcuses #Results
---
Focus on being productive instead of busy.

#Productivity #Focus
---
Fall seven times. Stand up eight.

#Resilience #NeverGiveUp
---
If you want something you've never had, do something you've never done.

#Change #Courage
---
Work hard in silence. Let your success be your noise.

#Hustle #Success
---
Average is a choice. So is excellence.

#Excellence #Choice
---
Life doesn't get easier. You get stronger.

#Strength #Growth
---
The best time to plant a tree was 20 years ago. The second best time is now.

#StartNow #Patience
---
Replace "I can't" with "How can I?"

#Mindset #ProblemSolving
---
Make today so good that yesterday gets jealous.

#NewDay #Positivity
---
Success is rented, and rent is due every day.

#Success #Consistency
---
Win the morning, win the day.

#MorningRoutine #Discipline
---
Behind every successful person is a lot of unsuccessful years.

#Success #Persistence
---
You can have results or excuses. Not both.

#Results #NoExcuses
---
Don't be pushed by your problems. Be led by your dreams.

#Dreams #Purpose
---
Push yourself, because no one else is going to do it for you.

#SelfDiscipline #Hustle
---
Good things come to those who work for them.

#HardWork #Success
---
Do something today that your future self will thank you for.

#FutureSelf #Action
---
The expert in anything was once a beginner who kept going.

#Beginner #KeepGoing
---
Be the energy you want to attract.

#Energy #Positivity
---
Start before you're ready. Ready comes from starting.

#StartNow #Action
---
A negative mind will never give you a positive life.

#PositiveThinking #Mindset
---
Doing your best today is enough. Do it again tomorrow.

#Effort #Consistency
---
Great things take time. Keep building.

#Patience #Building
---
Stop doubting yourself. Work hard and make it happen.

#SelfBelief #HardWork
---
Your comfort zone is beautiful, but nothing ever grows there.

#ComfortZone #Growth
---
The pain you feel today will be the strength you feel tomorrow.

#Strength #Growth
---
Keep your eyes on the goal and your feet on the path.

#Focus #Goals
---
If the plan doesn't work, change the plan, not the goal.

#Goals #Adapt
---
Be patient with yourself. Nothing in nature blooms all year.

#Patience #SelfCompassion
---
Opportunities don't happen. You create them.

#Opportunity #Hustle
---
Starve your distractions. Feed your focus.

#Focus #Discipline
---
Don't stop until you're proud.

#Pride #KeepGoing
---
Little by little becomes a lot.

#SmallSteps #Progress
---
Dreams don't work unless you do.

#Dreams #HardWork
---
Make yourself a priority. Your future depends on it.

#SelfCare #Priorities
---
You can't go back and change the beginning, but you can start now and change the ending.

#NewBeginnings #Change
---
Believe you can and you're halfway there.

#SelfBelief #Motivation
---
A river cuts through rock not because of its power but because of its persistence.

#Persistence #Patience
---
Train your mind to see the good in every situation.

#Positivity #Mindset
---
Every day is a chance to get it right.

#NewDay #SecondChances
---
Wealth is built quietly: earn, save, invest, repeat.

#Wealth #Money
---
Stay humble when you win. Stay hungry when you lose.

#Humble #Hungry
---
It's not about perfect. It's about effort.

#Effort #Progress
---
Learn from yesterday, work for today, hope for tomorrow.

#Learn #Hope
---
Surround yourself with people who push you to grow.

#Circle #Growth
---
Fear kills more dreams than failure ever will.

#Fear #Dreams
---
Don't downgrade your dream to fit your reality. Upgrade your conviction to match your dream.

#Dreams #Conviction
---
When you feel like quitting, remember why you started.

#RememberWhy #KeepGoing
---
Weak people revenge. Strong people forgive. Intelligent people ignore.

#Strength #Wisdom
---
Act as if what you do makes a difference. It does.

#Purpose #Impact
---
Dedication, hard work and patience. That's the whole formula.

#Formula #Success
---
A smooth sea never made a skilled sailor.

#Challenges #Growth
---
Be addicted to bettering yourself.

#SelfImprovement #Growth
---
Health is the real wealth. Protect it daily.

#Health #Wealth
---
Your mindset is the only thing you fully control. Control it well.

#Mindset #Control
---
Don't wish for it. Work for it.

#WorkForIt #Hustle
---
Simple rule: every day, one step closer.

#OneStep #Progress
---
Take the risk or lose the chance.

#Risk #Opportunity
---
Pressure makes diamonds. Don't run from it.

#Pressure #Strength
---
Progress, not perfection.

#Progress #Mindset
---
You will never regret being kind, being honest, or working hard.

#Kindness #Integrity
---
Luck is what happens when preparation meets opportunity.

#Preparation #Luck
---
A strong mind can handle a hard day.

#MentalStrength #Resilience
---
Don't limit your challenges. Challenge your limits.

#Limits #Growth
---
The secret of getting ahead is getting started.

#GetStarted #Action
---
Respect yourself enough to walk away from anything that no longer serves you.

#SelfRespect #Boundaries
---
Don't be busy. Be effective.

#Effective #Productivity
---
Where focus goes, energy flows. Where energy flows, results grow.

#Focus #Results
---
Work until your idols become your rivals.

#Ambition #Hustle
---
Tough times never last, but tough people do.

#ToughTimes #Resilience
---
Doubt your doubts before you doubt your dreams.

#Dreams #SelfBelief
---
The man who moves a mountain begins by carrying away small stones.

#SmallSteps #Persistence
---
Do it with passion or not at all.

#Passion #Excellence
---
The journey of a thousand miles begins with a single step. Take it today.

#FirstStep #Journey
---
Comfort is the enemy of achievement.

#Comfort #Achievement
---
Learn to say no. Protect your time and your peace.

#Boundaries #Peace
---
You don't drown by falling in the water. You drown by staying there.

#Resilience #GetUp
---
Stay focused. Stay consistent. Stay patient. The results will come.

#Focus #Consistency
---
Make peace with your past so it doesn't spoil your present.

#Peace #Healing
---
Sometimes the smallest step in the right direction ends up being the biggest step of your life.

#SmallSteps #Direction
---
Energy and persistence conquer all things.

#Energy #Persistence
---
Don't waste your energy on things you can't change.

#LetGo #Focus
---
You were given this life because you're strong enough to live it.

#Strength #Purpose
---
Beautiful things happen when you distance yourself from negativity.

#Positivity #Peace
---
Be the hardest worker in the room.

#HardWork #Hustle
---
Every champion was once a contender who refused to give up.

#Champion #NeverGiveUp
---
Start each day with a grateful heart.

#Gratitude #Mindset
---
Direction matters more than speed. Make sure you're facing the right way.

#Direction #Goals
---
The harder the battle, the sweeter the victory.

#Victory #Strength
---
Your actions reveal your priorities. Choose them carefully.

#Priorities #Action
---
If it's important, you'll find a way. If not, you'll find an excuse.

#Priorities #NoExcuses
---
One hour of focused work beats a whole day of distraction.

#DeepWork #Focus
---
Mindset is everything. Fix the inside and the outside follows.

#Mindset #Growth
---
Success is never owned. It is rented, and the rent is due every day.

#Success #Discipline
---
Stop overthinking. Start doing.

#Action #Overthinking
---
Have the courage to be disliked. Your path is yours.

#Courage #Authenticity
---
The future belongs to those who prepare for it today.

#Future #Preparation
---
Visualise your highest self. Then start showing up as that person.

#HighestSelf #Growth
---
Not every day will be good, but there is something good in every day.

#Gratitude #Positivity
---
Build a life you don't need a vacation from.

#Purpose #Lifestyle
---
Sacrifice a few years of comfort for a lifetime of freedom.

#Sacrifice #Freedom
---
Give yourself credit for how far you've come.

#SelfLove #Progress
---
Clarity comes from action, not from thought.

#Clarity #Action
---
The best project you'll ever work on is you.

#SelfImprovement #Growth
---
Don't be upset by the results you didn't get from the work you didn't do.

#Accountability #Results
---
Silence the noise. Do the work. Let time do the rest.

#Focus #Patience
---
Keep going. Everything you need will come at the perfect time.

#Faith #Patience
---
What consumes your mind controls your life.

#Mindset #Focus
---
You are capable of far more than you think.

#SelfBelief #Potential
---
Growth is painful. Change is painful. But nothing is as painful as staying stuck.

#Growth #Change
---
Winners focus on winning. Losers focus on winners.

#Focus #Winning
---
Decide what you want. Then pay the price.

#Goals #Sacrifice
---
Even the darkest night ends and the sun rises.

#Hope #NewDay
---
Wake up. Work hard. Repeat. Results are a matter of time.

#Hustle #Consistency
---
Be proud of yourself for how hard you're trying.

#SelfLove #Effort
---
Problems are not stop signs. They are guidelines.

#Problems #Mindset
---
The man on top of the mountain didn't fall there.

#Climb #HardWork
---
Prove them wrong with your results, not your words.

#Results #Hustle
---
Let your faith be bigger than your fear.

#Faith #Courage
---
If you get tired, learn to rest. Never learn to quit.

#Rest #NeverQuit
---
Happiness is not a destination. It's a way of travelling.

#Happiness #Mindset
---
Count your blessings, not your problems.

#Gratitude #Positivity
---
Your biggest competitor is your own self-doubt.

#SelfDoubt #Confidence
---
Make the rest of your life the best of your life.

#Life #Purpose
---
Trust yourself. You've survived a lot, and you'll survive whatever is coming.

#SelfTrust #Resilience
---
Earn it. Then own it.

#Earn #Ownership
---
You don't have to be great to start, but you have to start to be great.

#Start #Greatness
---
Rise above the storm and you will find the sunshine.

#Hope #Strength
---
Keep your head up, your standards high, and your heart open.

#Standards #Positivity
---
Do more things that make you forget to check your phone.

#Presence #Focus
---
Take care of your body. It's the only place you have to live.

#Health #SelfCare
---
Winners are not people who never fail, but people who never quit.

#Winners #NeverQuit
---
Today's accomplishments were yesterday's impossibilities.

#Possible #Progress
---
Choose discipline over regret, every single time.

#Discipline #NoRegrets
---
Be fearless in the pursuit of what sets your soul on fire.

#Passion #Fearless
---
Nothing worth having comes easy.

#HardWork #Worth
---
You didn't come this far to only come this far.

#KeepGoing #Progress
---
The best revenge is massive success.

#Success #Focus
---
Keep building. Someday the view will be worth it.

#Build #Patience
```
