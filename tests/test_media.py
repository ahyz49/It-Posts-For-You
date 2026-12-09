import os

import pytest
from media_factory import photo, video
from PIL import Image

from itposts.db import PostType
from itposts.media import DEFAULT_LIMITS, Limits, MediaError, VideoInfo, fix, parse_probe, plan_video, probe

# Small sizes so the real ffmpeg tests take a second, not a minute.
SMALL = Limits(story_size=(180, 320), min_vertical=(90, 160), photo_max_side=512, video_max_side=320,
               reel_seconds=(1, 3), story_seconds=(1, 2))


@pytest.fixture
def out(tmp_path):
    return tmp_path / "fixed"


# ------------------------------------------------------------------ photos

def test_good_feed_photo_is_left_alone(tmp_path, out):
    src = photo(tmp_path / "a.jpg")
    r = fix(src, PostType.PHOTO, out, SMALL)
    assert r.path == src and not r.changed


def test_png_with_transparency_is_fine_for_the_feed(tmp_path, out):
    src = photo(tmp_path / "a.png", mode="RGBA")
    assert fix(src, PostType.PHOTO, out, SMALL).path == src


@pytest.mark.parametrize("name,fmt", [("a.webp", "WEBP"), ("a.bmp", "BMP"), ("a.tiff", "TIFF")])
def test_other_formats_become_jpeg(tmp_path, out, name, fmt):
    r = fix(photo(tmp_path / name, fmt=fmt), PostType.PHOTO, out, SMALL)
    assert r.path.suffix == ".jpg" and r.path.parent == out
    assert r.changes == [f"converted {fmt} to JPEG"]
    with Image.open(r.path) as img:
        assert img.format == "JPEG" and img.size == (400, 300)


def test_heic_becomes_jpeg(tmp_path, out):
    pillow_heif = pytest.importorskip("pillow_heif")
    src = tmp_path / "iphone.heic"
    try:
        pillow_heif.from_pillow(Image.new("RGB", (300, 200), "red")).save(src)
    except Exception as e:  # noqa: BLE001 - some builds can read HEIC but not write it
        pytest.skip(f"can't write HEIC here: {e}")
    r = fix(src, PostType.PHOTO, out, SMALL)
    assert r.changes == ["converted HEIF to JPEG"]
    with Image.open(r.path) as img:
        assert img.format == "JPEG"


def test_camera_rotation_is_applied(tmp_path, out):
    src = photo(tmp_path / "phone.jpg", size=(400, 300), orientation=6)
    r = fix(src, PostType.PHOTO, out, SMALL)
    assert "turned it the right way up (camera rotation)" in r.changes
    with Image.open(r.path) as img:
        assert img.size == (300, 400) and img.getexif().get(0x0112) in (None, 1)


def test_photo_over_10_mb_is_shrunk(tmp_path, out):
    src = tmp_path / "huge.png"
    Image.frombytes("RGB", (2200, 2200), os.urandom(2200 * 2200 * 3)).save(src)
    assert src.stat().st_size > 10 * 1024 * 1024
    r = fix(src, PostType.PHOTO, out, SMALL)
    assert r.path.stat().st_size <= 10 * 1024 * 1024
    assert "resized from 2200x2200 to 512x512" in r.changes


def test_landscape_story_photo_goes_on_a_blurred_background(tmp_path, out):
    r = fix(photo(tmp_path / "wide.jpg", size=(400, 300)), PostType.STORY, out, SMALL)
    assert r.changes == ["placed 400x300 on a blurred 9:16 background (180x320)"]
    with Image.open(r.path) as img:
        assert img.size == (180, 320)


def test_nearly_vertical_story_photo_is_cropped(tmp_path, out):
    r = fix(photo(tmp_path / "tall.png", size=(300, 500), fmt="PNG"), PostType.STORY, out, SMALL)
    assert r.changes[0] == "cropped 300x500 to 9:16 (180x320)"
    with Image.open(r.path) as img:
        assert (img.size, img.format) == ((180, 320), "JPEG")


def test_transparent_story_photo_gets_a_white_background(tmp_path, out):
    r = fix(photo(tmp_path / "logo.png", size=(300, 300), mode="RGBA"), PostType.STORY, out, SMALL)
    with Image.open(r.path) as img:
        assert img.mode == "RGB" and img.size == (180, 320)


def test_good_story_photo_is_left_alone(tmp_path, out):
    src = photo(tmp_path / "s.jpg", size=(180, 320))
    assert fix(src, PostType.STORY, out, SMALL).path == src


def test_default_story_size_is_1080x1920(tmp_path, out):
    r = fix(photo(tmp_path / "s.jpg", size=(1080, 1350)), PostType.STORY, out)
    with Image.open(r.path) as img:
        assert img.size == DEFAULT_LIMITS.story_size == (1080, 1920)


def test_unreadable_and_wrong_files(tmp_path, out):
    bad = tmp_path / "bad.jpg"
    bad.write_bytes(b"not a picture")
    with pytest.raises(MediaError, match="isn't a picture"):
        fix(bad, PostType.PHOTO, out, SMALL)
    with pytest.raises(MediaError, match="missing"):
        fix(tmp_path / "gone.jpg", PostType.PHOTO, out, SMALL)
    with pytest.raises(MediaError, match="needs a video"):
        fix(photo(tmp_path / "p.jpg"), PostType.REEL, out, SMALL)
    clip = tmp_path / "c.mp4"
    clip.write_bytes(b"x")
    with pytest.raises(MediaError, match="needs a picture"):
        fix(clip, PostType.PHOTO, out, SMALL)
    with pytest.raises(MediaError, match="isn't a video"):
        fix(clip, PostType.REEL, out, SMALL)


def test_text_posts_need_no_file(tmp_path, out):
    assert not fix(tmp_path / "unused", PostType.TEXT, out).changed


# ------------------------------------------------------------------ reading videos

FFMPEG_REEL = """Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'test-reel.mp4':
  Duration: 00:00:08.00, start: 0.000000, bitrate: 2146 kb/s
  Stream #0:0[0x1](und): Video: h264 (High) (avc1 / 0x31637661), yuv420p(progressive), 1080x1920 \
[SAR 1:1 DAR 9:16], 2007 kb/s, 30 fps, 30 tbr, 15360 tbn (default)
  Stream #0:1[0x2](und): Audio: aac (LC) (mp4a / 0x6134706D), 48000 Hz, stereo, fltp, 127 kb/s (default)
"""

FFMPEG_PHONE = """Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'IMG_0001.MOV':
  Duration: 00:01:35.47, start: 0.000000, bitrate: 9000 kb/s
  Stream #0:0[0x1](und): Video: hevc (Main 10) (hvc1 / 0x31637668), yuv420p10le(tv, bt2020nc),\
 1920x1080, 8000 kb/s, 59.94 fps, 59.94 tbr, 600 tbn (default)
    Side data:
      displaymatrix: rotation of -90.00 degrees
  Stream #0:1[0x2](und): Audio: aac (LC) (mp4a / 0x6134706D), 44100 Hz, mono, fltp, 96 kb/s (default)
"""


def test_parse_ffmpeg_output():
    assert parse_probe(FFMPEG_REEL) == VideoInfo(1080, 1920, 8.0, 30.0, "h264", "yuv420p", "aac", 48000,
                                                 "stereo")
    phone = parse_probe(FFMPEG_PHONE)
    assert (phone.width, phone.height) == (1080, 1920)   # rotated: shown upright
    assert (phone.vcodec, phone.pix_fmt, phone.fps) == ("hevc", "yuv420p10le", 59.94)
    assert (phone.duration, phone.sample_rate, phone.channels) == (95.47, 44100, "mono")


def test_parse_rejects_non_video():
    with pytest.raises(MediaError, match="isn't a video"):
        parse_probe("Input #0, mp3, from 'song.mp3':\n  Stream #0:0: Audio: mp3, 44100 Hz, stereo")


# ------------------------------------------------------------------ planning (no ffmpeg)

GOOD = parse_probe(FFMPEG_REEL)


def info(**kw):
    return VideoInfo(**{**GOOD.__dict__, **kw})


def test_compliant_reel_needs_nothing():
    assert plan_video(GOOD, PostType.REEL, ".mp4").changes == []
    assert plan_video(GOOD, PostType.STORY, ".mp4").changes == []
    assert plan_video(GOOD, PostType.VIDEO, ".mp4").changes == []


def test_phone_video_for_a_reel():
    p = plan_video(parse_probe(FFMPEG_PHONE), PostType.REEL, ".MOV")
    assert p.changes == [
        "converted HEVC video to H.264",
        "cut from 1:35 to 1:30 (Reels allow 90 s)",
        "converted the sound to AAC 48 kHz stereo",
        "saved as MP4 (was MOV)",
    ]
    assert p.reencode_video and p.reencode_audio and p.duration == 90


def test_story_video_limit_is_60_seconds():
    p = plan_video(info(duration=75), PostType.STORY, ".mp4")
    assert p.changes == ["cut from 1:15 to 1:00 (Stories allow 60 s)"] and not p.reencode_video


@pytest.mark.parametrize("w,h,expect", [
    (1920, 1080, "placed 1920x1080 on a blurred 9:16 background (1080x1920)"),
    (1080, 1350, "placed 1080x1350 on a blurred 9:16 background (1080x1920)"),
    (1000, 1600, "cropped 1000x1600 to 9:16 (1080x1920)"),
    (360, 640, "enlarged 360x640 to 1080x1920 (Facebook's minimum is 540x960)"),
])
def test_reel_shapes(w, h, expect):
    p = plan_video(info(width=w, height=h), PostType.REEL, ".mp4")
    assert p.changes == [expect] and p.reencode_video


def test_feed_video_keeps_its_shape():
    assert plan_video(info(width=1920, height=1080), PostType.VIDEO, ".mp4").changes == []


def test_short_slow_silent_reel():
    p = plan_video(info(duration=2.0, fps=15.0, acodec=None, sample_rate=None, channels=None),
                   PostType.REEL, ".mp4")
    assert p.changes == [
        "lengthened from 2.0 s to 3 s by holding the last frame (Reels need at least 3 s)",
        "changed 15 fps to 30 fps",
        "added a silent sound track",
    ]
    assert p.add_silence and p.duration == 3 and p.fps == 30


def test_too_fast_reel_and_silent_feed_video():
    assert plan_video(info(fps=120.0), PostType.REEL, ".mp4").changes == ["changed 120 fps to 60 fps"]
    assert plan_video(info(acodec=None), PostType.VIDEO, ".mp4").changes == []


def test_mov_with_good_streams_is_only_repackaged():
    p = plan_video(GOOD, PostType.VIDEO, ".mov")
    assert p.changes == ["repackaged MOV as MP4"] and not p.reencode_video and not p.reencode_audio


# ------------------------------------------------------------------ real ffmpeg

def test_landscape_clip_becomes_a_valid_reel(tmp_path, out):
    src = video(tmp_path / "wide.mp4", size=(320, 240), seconds=1.5, pix_fmt="yuv444p")
    r = fix(src, PostType.REEL, out, SMALL)
    got = probe(r.path)
    assert (got.width, got.height, got.vcodec, got.pix_fmt) == (180, 320, "h264", "yuv420p")
    assert (got.acodec, got.sample_rate, got.channels) == ("aac", 48000, "stereo")
    assert any("blurred" in c for c in r.changes)


def test_long_reel_is_cut(tmp_path, out):
    r = fix(video(tmp_path / "long.mp4", size=(180, 320), seconds=5), PostType.REEL, out, SMALL)
    assert r.changes == ["cut from 0:05 to 0:03 (Reels allow 3 s)"]
    assert 2.9 <= probe(r.path).duration <= 3.2


def test_short_silent_slow_story_is_fixed(tmp_path, out):
    src = video(tmp_path / "blip.mp4", size=(180, 320), seconds=0.5, fps=15, audio=None)
    r = fix(src, PostType.STORY, out, SMALL)
    got = probe(r.path)
    assert 0.95 <= got.duration <= 1.2 and round(got.fps) == 30 and got.acodec == "aac"


def test_story_audio_is_normalised(tmp_path, out):
    src = video(tmp_path / "mono.mp4", size=(180, 320), rate=44100, layout="mono")
    r = fix(src, PostType.STORY, out, SMALL)
    assert r.changes == ["converted the sound to AAC 48 kHz stereo"]
    got = probe(r.path)
    assert (got.sample_rate, got.channels) == (48000, "stereo")


def test_old_avi_becomes_h264_mp4_for_the_feed(tmp_path, out):
    src = video(tmp_path / "old.avi", size=(640, 360), vcodec="mpeg4", audio="mp3")
    r = fix(src, PostType.VIDEO, out, SMALL)
    got = probe(r.path)
    assert r.path.suffix == ".mp4"
    assert (got.vcodec, got.acodec, max(got.width, got.height)) == ("h264", "aac", 320)
    assert "converted MPEG4 video to H.264" in r.changes


def test_good_video_is_not_copied(tmp_path, out):
    src = video(tmp_path / "ok.mp4", size=(180, 320), seconds=1.5)
    assert fix(src, PostType.REEL, out, SMALL).path == src
    assert not out.exists() or not any(out.iterdir())


def test_default_reel_size_is_1080x1920(tmp_path, out):
    r = fix(video(tmp_path / "w.mp4", size=(320, 240), seconds=3), PostType.REEL, out)
    got = probe(r.path)
    assert (got.width, got.height) == (1080, 1920)


def test_changes_are_logged(tmp_path, out):
    from itposts import paths
    from itposts.log import setup_logging

    setup_logging(paths.log_dir())
    fix(photo(tmp_path / "a.webp", fmt="WEBP"), PostType.PHOTO, out, SMALL)
    text = (paths.log_dir() / "itposts.log").read_text(encoding="utf-8")
    assert "Fixed a.webp for a photo: converted WEBP to JPEG" in text
