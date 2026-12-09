"""Small preview pictures for the library: photos shrunk with Pillow, videos as a frame grabbed by
ffmpeg with a play sign on it. Made once and kept in media/thumbs/ (the name depends on the file's
path, size and change time, so an edited file gets a new picture)."""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from itposts import paths
from itposts.media import MediaError, _run, is_video, probe

SIZE = 192


def thumbs_dir() -> Path:
    return paths.media_dir() / "thumbs"


def _key(path: Path, size: int) -> str:
    st = path.stat()
    raw = f"{path.resolve()}|{st.st_size}|{st.st_mtime_ns}|{size}"
    return hashlib.sha1(raw.encode()).hexdigest()[:20]


def thumbnail(path: Path, size: int = SIZE) -> Path:
    """A PNG at most ``size`` pixels on its longer side. Raises MediaError if it can't be made."""
    path = Path(path)
    if not path.is_file():
        raise MediaError(f"The file is missing: {path.name}")
    out = thumbs_dir() / f"{_key(path, size)}.png"
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    img = _video_frame(path) if is_video(path) else _open_photo(path)
    img.thumbnail((size, size), Image.Resampling.LANCZOS)
    if is_video(path):
        img = _play_sign(img)
    fd, tmp = tempfile.mkstemp(suffix=".png", dir=out.parent)   # unique, so two at once can't clash
    os.close(fd)
    img.save(tmp, "PNG")
    os.replace(tmp, out)
    return out


def _open_photo(path: Path) -> Image.Image:
    import itposts.media  # noqa: F401 - registers the HEIC/HEIF opener

    try:
        with Image.open(path) as im:
            im.seek(0)                                 # first frame of a GIF
            return ImageOps.exif_transpose(im).convert("RGB")
    except (OSError, ValueError) as e:
        raise MediaError(f"{path.name} isn't a picture this app can read.") from e


def _video_frame(path: Path) -> Image.Image:
    info = probe(path)
    at = 1.0 if info.duration > 2 else info.duration / 3
    with tempfile.TemporaryDirectory() as tmp:
        frame = Path(tmp) / "frame.png"
        _run(["-y", "-ss", f"{at:.2f}", "-i", str(path), "-frames:v", "1",
              "-vf", f"scale={SIZE * 2}:-2", str(frame)])
        if not frame.exists():
            raise MediaError(f"Couldn't take a picture from {path.name}.")
        with Image.open(frame) as im:
            return im.convert("RGB")


def _play_sign(img: Image.Image) -> Image.Image:
    img = img.convert("RGBA")
    w, h = img.size
    r = max(10, min(w, h) // 6)
    cx, cy = w // 2, h // 2
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(0, 0, 0, 140))
    t = r * 0.55
    d.polygon([(cx - t * 0.6, cy - t), (cx - t * 0.6, cy + t), (cx + t, cy)], fill=(255, 255, 255, 235))
    return Image.alpha_composite(img, layer).convert("RGB")
