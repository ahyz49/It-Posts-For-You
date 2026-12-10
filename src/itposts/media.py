"""Media fixer: makes photos and videos acceptable to Facebook before they are published.

`fix(path, post_type, out_dir)` returns a `Fixed` result: the file to publish (the original when
nothing needed changing) and a plain-English list of every change, which is also logged.

What it does, per post type (limits from Meta's docs, read 2026-12-09):
  photo   JPEG/PNG/GIF up to 10 MB; other formats (HEIC, WEBP, BMP, TIFF...) become JPEG;
          the camera's rotation is applied; very large photos are scaled to 2048 px.
  story   (photo) 1080x1920 JPEG, 9:16.  (video) like a Reel but at most 60 seconds.
  reel    MP4, H.264 + AAC 48 kHz stereo, 9:16 at least 540x960 (1080x1920 is made), 3–90 s,
          24–60 fps.
  video   (feed) MP4, H.264 + AAC; any shape.
Shapes: a picture close to 9:16 is cropped a little; anything else is placed on a blurred copy
of itself, so nothing is stretched and nothing important is cut off.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError

from itposts.db import PostType
from itposts.log import get_logger

log = get_logger()

try:  # iPhone photos (HEIC). pi-heif: reading only, LGPL libraries (pillow-heif's wheels are GPL).
    from pi_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # pragma: no cover
    pass

VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm", ".wmv", ".3gp", ".mpg", ".mpeg", ".flv"}
PHOTO_OK_SUFFIXES = {".jpg", ".jpeg", ".png", ".gif"}   # sent to Facebook as they are
PHOTO_MAX_BYTES = 10 * 1024 * 1024
STORY_RATIO = 9 / 16


class MediaError(Exception):
    """A file that can't be read or fixed. The message is shown to the user."""


@dataclass(frozen=True)
class Limits:
    """Target sizes and limits. Tests pass smaller values so the videos encode quickly."""

    story_size: tuple[int, int] = (1080, 1920)   # what 9:16 pictures and videos are made into
    min_vertical: tuple[int, int] = (540, 960)    # smallest Reel/Story video Facebook accepts
    photo_max_side: int = 2048                   # feed photos larger than this are scaled down
    video_max_side: int = 1920                   # feed videos re-encoded anyway are capped at this
    reel_seconds: tuple[float, float] = (3, 90)
    story_seconds: tuple[float, float] = (3, 60)
    fps: tuple[int, int] = (24, 60)
    ratio_tolerance: float = 0.01                # how close to 9:16 counts as 9:16
    crop_range: tuple[float, float] = (0.50, 0.65)  # width/height ratios that are cropped, not padded


DEFAULT_LIMITS = Limits()


@dataclass
class Fixed:
    path: Path
    changes: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.changes)


def is_video(path: Path) -> bool:
    return path.suffix.lower() in VIDEO_SUFFIXES


def fix(path: Path, post_type: PostType, out_dir: Path, limits: Limits = DEFAULT_LIMITS) -> Fixed:
    """Return a file ready for `post_type`, writing a fixed copy into out_dir when needed."""
    path = Path(path)
    if post_type == PostType.TEXT:
        return Fixed(path)
    if not path.is_file():
        raise MediaError(f"The file is missing: {path}. Was it moved or deleted?")
    out_dir.mkdir(parents=True, exist_ok=True)
    if is_video(path):
        if post_type == PostType.PHOTO:
            raise MediaError(f"A photo post needs a picture, not the video {path.name}.")
        result = _fix_video(path, post_type, out_dir, limits)
    else:
        if post_type in (PostType.VIDEO, PostType.REEL):
            raise MediaError(f"A {post_type} needs a video file, not {path.name}.")
        result = _fix_photo(path, post_type, out_dir, limits)
    for change in result.changes:
        log.info("Fixed %s for a %s: %s", path.name, post_type, change)
    return result


def _out_name(path: Path, post_type: PostType, suffix: str) -> str:
    st = path.stat()
    key = f"{path.resolve()}|{st.st_size}|{st.st_mtime_ns}|{post_type}".encode()
    return f"{path.stem[:40]}-{post_type}-{hashlib.sha1(key).hexdigest()[:8]}{suffix}"


def _size(wh: tuple[int, int]) -> str:
    return f"{wh[0]}x{wh[1]}"


# ---------------------------------------------------------------- photos


def _fix_photo(path: Path, post_type: PostType, out_dir: Path, limits: Limits) -> Fixed:
    try:
        with Image.open(path) as probe:
            fmt = (probe.format or "").upper()
            probe.verify()
        img = Image.open(path)
        img.load()
    except (UnidentifiedImageError, OSError, SyntaxError) as e:
        raise MediaError(f"{path.name} isn't a picture this tool can read ({e}).") from None

    changes: list[str] = []
    suffix = path.suffix.lower()
    animated = getattr(img, "is_animated", False)

    if suffix not in PHOTO_OK_SUFFIXES or fmt not in {"JPEG", "PNG", "GIF"}:
        changes.append(f"converted {fmt or suffix.lstrip('.').upper()} to JPEG")

    rotated = ImageOps.exif_transpose(img)
    if rotated.size != img.size or _orientation(img) not in (None, 1):
        changes.append("turned it the right way up (camera rotation)")
    img = rotated

    if post_type == PostType.STORY:
        target = limits.story_size
        ratio = img.width / img.height
        if abs(ratio - STORY_RATIO) > limits.ratio_tolerance:
            img, how = _to_vertical(img, target, limits)
            changes.append(how)
        elif img.size != target and (img.width > target[0] or img.width < limits.min_vertical[0]):
            changes.append(f"resized from {_size(img.size)} to {_size(target)}")
            img = img.resize(target, Image.LANCZOS)
        if animated:
            changes.append("used the first frame of the animated GIF (Stories show a still)")
    elif max(img.size) > limits.photo_max_side and (changes or path.stat().st_size > PHOTO_MAX_BYTES):
        before = img.size
        img = img.copy()
        img.thumbnail((limits.photo_max_side, limits.photo_max_side), Image.LANCZOS)
        changes.append(f"resized from {_size(before)} to {_size(img.size)}")

    if not changes and path.stat().st_size <= PHOTO_MAX_BYTES:
        return Fixed(path)

    if not changes and max(img.size) > limits.photo_max_side:  # too many bytes: scale first
        before = img.size
        img = img.copy()
        img.thumbnail((limits.photo_max_side, limits.photo_max_side), Image.LANCZOS)
        changes.append(f"resized from {_size(before)} to {_size(img.size)}")

    if img.mode not in ("RGB", "L"):
        if img.mode in ("RGBA", "LA", "P") and _has_alpha(img):
            changes.append("filled the transparent background with white")
        img = _flatten(img)

    out = out_dir / _out_name(path, post_type, ".jpg")
    quality = 92
    while True:
        img.save(out, "JPEG", quality=quality, optimize=True, progressive=True)
        if out.stat().st_size <= PHOTO_MAX_BYTES or quality <= 60:
            break
        quality -= 8
    if out.stat().st_size > PHOTO_MAX_BYTES:
        img.thumbnail((img.width * 3 // 4, img.height * 3 // 4), Image.LANCZOS)
        img.save(out, "JPEG", quality=quality, optimize=True)
        if out.stat().st_size > PHOTO_MAX_BYTES:
            raise MediaError(f"{path.name} is still over 10 MB after shrinking it.")
    if quality < 92:
        changes.append("lowered the JPEG quality to fit under Facebook's 10 MB limit")
    if not any(c.startswith("converted") for c in changes) and suffix != ".jpg" and suffix != ".jpeg":
        changes.append(f"saved as JPEG (was {suffix.lstrip('.').upper()})")
    return Fixed(out, changes)


def _orientation(img: Image.Image) -> int | None:
    try:
        return img.getexif().get(0x0112)
    except Exception:  # noqa: BLE001 - broken EXIF is treated as "no rotation"
        return None


def _has_alpha(img: Image.Image) -> bool:
    if img.mode == "P":
        return "transparency" in img.info
    return img.mode in ("RGBA", "LA")


def _flatten(img: Image.Image) -> Image.Image:
    if img.mode == "P":
        img = img.convert("RGBA")
    if img.mode in ("RGBA", "LA"):
        bg = Image.new("RGB", img.size, "white")
        bg.paste(img.convert("RGBA"), mask=img.convert("RGBA").getchannel("A"))
        return bg
    return img.convert("RGB")


def _to_vertical(img: Image.Image, target: tuple[int, int], limits: Limits) -> tuple[Image.Image, str]:
    img = _flatten(img) if img.mode not in ("RGB", "L") else img.convert("RGB")
    ratio = img.width / img.height
    lo, hi = limits.crop_range
    if lo <= ratio <= hi:
        how = f"cropped {_size(img.size)} to 9:16 ({_size(target)})"
        return ImageOps.fit(img, target, Image.LANCZOS), how
    bg = ImageOps.fit(img, target, Image.LANCZOS).filter(ImageFilter.GaussianBlur(max(target) // 40))
    fg = ImageOps.contain(img, target, Image.LANCZOS)
    bg.paste(fg, ((target[0] - fg.width) // 2, (target[1] - fg.height) // 2))
    return bg, f"placed {_size(img.size)} on a blurred 9:16 background ({_size(target)})"


# ---------------------------------------------------------------- videos


@dataclass(frozen=True)
class VideoInfo:
    width: int            # as displayed (rotation applied)
    height: int
    duration: float
    fps: float
    vcodec: str
    pix_fmt: str
    acodec: str | None = None
    sample_rate: int | None = None
    channels: str | None = None


def find_ffmpeg() -> str:
    """ffmpeg to use: ITPOSTS_FFMPEG, the copy bundled with the app, or one on PATH."""
    override = os.environ.get("ITPOSTS_FFMPEG")
    if override:
        return override
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001 - missing package or binary: fall back to PATH
        found = shutil.which("ffmpeg")
        if found:
            return found
    raise MediaError("ffmpeg (needed to fix videos) is missing. Reinstall IT Posts For You.")


def _run(args: list[str]) -> subprocess.CompletedProcess:
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    return subprocess.run([find_ffmpeg(), "-hide_banner", *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", creationflags=flags)


def probe(path: Path) -> VideoInfo:
    """Read a video's details from `ffmpeg -i` (the bundled ffmpeg has no ffprobe)."""
    text = _run(["-i", str(path)]).stderr
    return parse_probe(text, path.name)


def parse_probe(text: str, name: str = "the video") -> VideoInfo:
    vline = re.search(r"Stream #\S+.*?: Video: (.+)", text)
    if not vline:
        raise MediaError(f"{name} isn't a video this tool can read.")
    v = vline.group(1)
    vcodec = v.split()[0].strip(",")
    pix = re.search(r"\), ([a-z0-9_]+)[(,]", v) or re.search(r", ([a-z]+[0-9]*p[a-z0-9]*)[(,]", v)
    dims = re.search(r", (\d{2,5})x(\d{2,5})", v)
    fps = re.search(r"([\d.]+) fps", v) or re.search(r"([\d.]+) tbr", v)
    dur = re.search(r"Duration: (\d+):(\d+):([\d.]+)", text)
    if not dims:
        raise MediaError(f"{name}: couldn't read the video size.")
    w, h = int(dims.group(1)), int(dims.group(2))
    rot = re.search(r"rotation of (-?[\d.]+) degrees", text, re.I) or re.search(r"rotate\s*:\s*(-?\d+)", text)
    if rot and round(abs(float(rot.group(1)))) % 180 == 90:
        w, h = h, w
    duration = (int(dur.group(1)) * 3600 + int(dur.group(2)) * 60 + float(dur.group(3))) if dur else 0.0
    acodec = rate = channels = None
    aline = re.search(r"Stream #\S+.*?: Audio: (.+)", text)
    if aline:
        a = aline.group(1)
        acodec = a.split()[0].strip(",")
        r = re.search(r"(\d+) Hz", a)
        rate = int(r.group(1)) if r else None
        c = re.search(r"Hz, ([^,]+)", a)
        channels = c.group(1).strip() if c else None
    return VideoInfo(w, h, duration, float(fps.group(1)) if fps else 0.0, vcodec,
                     pix.group(1) if pix else "", acodec, rate, channels)


@dataclass
class VideoPlan:
    """What ffmpeg must do. Built by plan_video (pure, so it is easy to test)."""

    changes: list[str] = field(default_factory=list)
    filters: list[str] = field(default_factory=list)   # video filter chain (re-encodes the video)
    reencode_video: bool = False
    reencode_audio: bool = False
    add_silence: bool = False
    fps: int | None = None
    duration: float | None = None    # output length when it changes (trim or extend)
    extend_by: float = 0.0


def plan_video(info: VideoInfo, post_type: PostType, suffix: str,
               limits: Limits = DEFAULT_LIMITS) -> VideoPlan:
    p = VideoPlan()
    vertical = post_type in (PostType.REEL, PostType.STORY)

    if info.vcodec != "h264":
        p.reencode_video = True
        p.changes.append(f"converted {info.vcodec.upper()} video to H.264")
    elif info.pix_fmt and info.pix_fmt != "yuv420p":
        p.reencode_video = True
        p.changes.append(f"converted the colour format {info.pix_fmt} to yuv420p")

    if vertical:
        tw, th = limits.story_size
        ratio = info.width / info.height
        if abs(ratio - STORY_RATIO) > limits.ratio_tolerance:
            lo, hi = limits.crop_range
            fit = f"scale={tw}:{th}:force_original_aspect_ratio=increase,crop={tw}:{th}"
            if lo <= ratio <= hi:
                p.filters.append(fit)
                p.changes.append(f"cropped {info.width}x{info.height} to 9:16 ({tw}x{th})")
            else:
                p.filters.append(
                    f"split[bg][fg];[bg]{fit},boxblur=20:2[bg2];"
                    f"[fg]scale={tw}:{th}:force_original_aspect_ratio=decrease[fg2];"
                    f"[bg2][fg2]overlay=(W-w)/2:(H-h)/2"
                )
                p.changes.append(
                    f"placed {info.width}x{info.height} on a blurred 9:16 background ({tw}x{th})")
        elif info.width < limits.min_vertical[0] or info.height < limits.min_vertical[1]:
            p.filters.append(f"scale={tw}:{th}")
            p.changes.append(f"enlarged {info.width}x{info.height} to {tw}x{th} (Facebook's minimum is "
                             f"{limits.min_vertical[0]}x{limits.min_vertical[1]})")
        elif info.width % 2 or info.height % 2:
            p.filters.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")
            p.changes.append("evened out the video size for H.264")

        lo_s, hi_s = limits.reel_seconds if post_type == PostType.REEL else limits.story_seconds
        kind = "Reels" if post_type == PostType.REEL else "Stories"
        if info.duration > hi_s:
            p.duration = hi_s
            p.changes.append(f"cut from {_clock(info.duration)} to {_clock(hi_s)} ({kind} allow {hi_s:g} s)")
        elif 0 < info.duration < lo_s:
            p.duration = lo_s
            p.extend_by = lo_s - info.duration
            p.filters.append(f"tpad=stop_mode=clone:stop_duration={p.extend_by:.3f}")
            p.changes.append(f"lengthened from {info.duration:.1f} s to {lo_s:g} s by holding the last frame "
                             f"({kind} need at least {lo_s:g} s)")

        lo_f, hi_f = limits.fps
        if info.fps and info.fps > hi_f + 0.5:
            p.fps = hi_f
        elif info.fps and info.fps < lo_f - 0.5:
            p.fps = 30
        if p.fps:
            p.changes.append(f"changed {info.fps:g} fps to {p.fps} fps")
    else:  # feed video: any shape, but H.264 needs even sizes
        if info.width % 2 or info.height % 2:
            p.filters.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")
            p.changes.append("evened out the video size for H.264")
        if p.reencode_video and max(info.width, info.height) > limits.video_max_side:
            m = limits.video_max_side
            p.filters.insert(0, f"scale='if(gt(iw,ih),{m},-2)':'if(gt(iw,ih),-2,{m})'")
            p.changes.append(f"scaled down from {info.width}x{info.height} (longest side {m})")

    if p.filters or p.fps:
        p.reencode_video = True

    if info.acodec is None:
        if vertical:
            p.add_silence = True
            p.changes.append("added a silent sound track")
    elif info.acodec != "aac" or (vertical and (info.sample_rate != 48000 or info.channels != "stereo")):
        p.reencode_audio = True
        p.changes.append("converted the sound to AAC 48 kHz stereo")
    if p.extend_by and info.acodec is not None:
        p.reencode_audio = True

    if suffix.lower() not in (".mp4",) and not p.changes:
        p.changes.append(f"repackaged {suffix.lstrip('.').upper()} as MP4")
    elif suffix.lower() not in (".mp4",):
        p.changes.append(f"saved as MP4 (was {suffix.lstrip('.').upper()})")
    return p


def _clock(seconds: float) -> str:
    m, s = divmod(round(seconds), 60)
    return f"{m}:{s:02d}"


def _fix_video(path: Path, post_type: PostType, out_dir: Path, limits: Limits) -> Fixed:
    info = probe(path)
    plan = plan_video(info, post_type, path.suffix, limits)
    if not plan.changes:
        return Fixed(path)
    out = out_dir / _out_name(path, post_type, ".mp4")
    args = ["-y", "-i", str(path)]
    if plan.add_silence:
        args += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
    if plan.duration:
        args += ["-t", f"{plan.duration:.3f}"]
    if plan.reencode_video:
        args += ["-filter_complex", _graph(plan.filters), "-map", "[v]"]
        args += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-profile:v", "high"]
        if plan.fps:
            args += ["-r", str(plan.fps)]
    else:
        args += ["-map", "0:v:0", "-c:v", "copy"]
    args += ["-map", "1:a:0" if plan.add_silence else "0:a:0?"]
    if plan.add_silence or plan.reencode_audio:
        args += ["-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2"]
        if plan.extend_by and not plan.add_silence:
            args += ["-af", "apad"]
    else:
        args += ["-c:a", "copy"]
    if plan.add_silence and not plan.duration:
        args += ["-shortest"]
    args += ["-movflags", "+faststart", str(out)]
    done = _run(args)
    if done.returncode != 0 or not out.is_file():
        tail = " ".join(done.stderr.strip().splitlines()[-2:])
        out.unlink(missing_ok=True)
        raise MediaError(f"Couldn't fix {path.name}: {tail or 'ffmpeg failed'}")
    _check_result(out, post_type, limits, path.name)
    return Fixed(out, plan.changes)


def _graph(filters: list[str]) -> str:
    """The ffmpeg filter graph for a plan's filters, ending in the output label [v]."""
    chain = ";".join(f for f in filters if "[" in f)  # a split/overlay graph, if any
    simple = [f for f in filters if "[" not in f]
    head = f"[0:v]{chain}[pad];[pad]" if chain else "[0:v]"
    return head + ",".join([*simple, "setsar=1", "format=yuv420p"]) + "[v]"


@dataclass
class Still:
    """One frame of a video, shaped exactly as the fixed video will be (for the preview)."""

    path: Path
    info: VideoInfo          # the original video
    plan: VideoPlan          # what fixing it will change
    at: float                # where the frame was taken, in seconds

    @property
    def seconds(self) -> float:
        """How long the posted video will be."""
        return self.plan.duration or self.info.duration


def video_still(path: Path, post_type: PostType, out: Path, limits: Limits = DEFAULT_LIMITS) -> Still:
    """A frame of the video after the same shaping as `fix`, without encoding the whole video."""
    path = Path(path)
    if not path.is_file():
        raise MediaError(f"The file is missing: {path}. Was it moved or deleted?")
    if post_type not in (PostType.VIDEO, PostType.REEL, PostType.STORY):
        raise MediaError(f"A {post_type} post needs a picture, not the video {path.name}.")
    info = probe(path)
    plan = plan_video(info, post_type, path.suffix, limits)
    at = min(1.0, info.duration / 2) if info.duration else 0.0   # 1 s in: past any fade from black
    shaping = [f for f in plan.filters if not f.startswith("tpad")]   # length changes don't show
    out.parent.mkdir(parents=True, exist_ok=True)
    done = _run(["-y", "-ss", f"{at:.3f}", "-i", str(path), "-filter_complex", _graph(shaping),
                 "-map", "[v]", "-frames:v", "1", "-q:v", "3", "-update", "1", str(out)])
    if done.returncode != 0 or not out.is_file():
        tail = " ".join(done.stderr.strip().splitlines()[-2:])
        raise MediaError(f"Couldn't take a frame from {path.name}: {tail or 'ffmpeg failed'}")
    return Still(out, info, plan, at)


def overlay_video(path: Path, layer: Path, out: Path) -> Path:
    """Lay a transparent picture (same size as the video) over the whole video."""
    args = ["-y", "-i", str(path), "-i", str(layer), "-filter_complex",
            "[0:v][1:v]overlay=0:0,format=yuv420p[v]", "-map", "[v]", "-map", "0:a:0?",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-profile:v", "high",
            "-c:a", "copy", "-movflags", "+faststart", str(out)]
    done = _run(args)
    if done.returncode != 0 or not out.is_file():
        tail = " ".join(done.stderr.strip().splitlines()[-2:])
        out.unlink(missing_ok=True)
        raise MediaError(f"Couldn't add the text to {path.name}: {tail or 'ffmpeg failed'}")
    return out


def _check_result(out: Path, post_type: PostType, limits: Limits, name: str) -> None:
    """Re-read the fixed file so a fixer bug shows up here, not as a Facebook rejection."""
    info = probe(out)
    problems = plan_video(info, post_type, ".mp4", limits).changes
    if post_type in (PostType.REEL, PostType.STORY):
        # ±0.1 s rounding in the container is normal; ignore duration-only differences.
        problems = [c for c in problems if not c.startswith(("lengthened", "cut from"))]
    if problems:
        raise MediaError(f"Fixed {name}, but the result still needs: {'; '.join(problems)}.")


