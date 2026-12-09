"""Builds small test photos and videos with Pillow and the same ffmpeg the app uses."""

from __future__ import annotations

import subprocess
from pathlib import Path

from PIL import Image

from itposts.media import find_ffmpeg


def photo(path: Path, size=(400, 300), mode="RGB", fmt=None, orientation=None, **save) -> Path:
    color = (200, 60, 40, 128) if mode == "RGBA" else (200, 60, 40)
    img = Image.new(mode, size, color if mode != "L" else 128)
    if orientation:
        exif = Image.Exif()
        exif[0x0112] = orientation
        save["exif"] = exif
    img.save(path, fmt, **save)
    return path


def video(path: Path, size=(320, 240), seconds=1.0, fps=30, vcodec="libx264", pix_fmt="yuv420p",
          audio: str | None = "aac", rate=48000, layout="stereo", extra=()) -> Path:
    w, h = size
    args = [find_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"testsrc=size={w}x{h}:rate={fps}:duration={seconds}"]
    if audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency=440:sample_rate={rate}:duration={seconds}"]
    args += ["-c:v", vcodec, "-pix_fmt", pix_fmt]
    if vcodec == "libx264":
        args += ["-preset", "ultrafast"]
    if audio:
        args += ["-c:a", audio, "-ac", "2" if layout == "stereo" else "1"]
    args += [*extra, str(path)]
    subprocess.run(args, check=True)
    return path
