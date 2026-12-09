import pytest
from media_factory import photo, video
from PIL import Image
from test_media import SMALL

from itposts.cards import Brand
from itposts.db import PostType
from itposts.media import MediaError, probe
from itposts.prepare import prepare


def test_text_post_passes_through(tmp_path):
    r = prepare(PostType.TEXT, tmp_path, text="Hi", title="T")
    assert (r.request.text, r.request.title, r.changes) == ("Hi", "T", [])


def test_quote_card_for_the_feed_keeps_title_as_post_text(tmp_path):
    r = prepare(PostType.PHOTO, tmp_path, quote="Keep going.", title="Monday", brand=Brand("AB"))
    assert r.changes == ["made a quote card (1080x1350)"]
    assert r.request.title == "Monday" and r.request.file.parent == tmp_path
    with Image.open(r.request.file) as img:
        assert img.size == (1080, 1350)


def test_quote_card_story(tmp_path):
    r = prepare(PostType.STORY, tmp_path, quote="Keep going.")
    with Image.open(r.request.file) as img:
        assert img.size == (1080, 1920)


def test_quote_card_cannot_be_a_video(tmp_path):
    with pytest.raises(MediaError, match="photo or a Story"):
        prepare(PostType.REEL, tmp_path, quote="Keep going.")


def test_missing_file(tmp_path):
    with pytest.raises(MediaError, match="needs a photo or video"):
        prepare(PostType.PHOTO, tmp_path)


def test_feed_photo_keeps_title_and_description_as_post_text(tmp_path):
    src = photo(tmp_path / "a.jpg")
    r = prepare(PostType.PHOTO, tmp_path / "out", file=src, title="T", description="D")
    assert r.request.file == src and (r.request.title, r.request.description) == ("T", "D")


def test_story_photo_gets_its_text_drawn_on(tmp_path):
    src = photo(tmp_path / "wide.jpg", size=(400, 300))
    r = prepare(PostType.STORY, tmp_path / "out", file=src, title="Sale", description="Today only")
    assert r.changes[-1] == "drew the title and description on the Story"
    assert (r.request.title, r.request.description) == ("", "")
    with Image.open(r.request.file) as img:
        assert img.size == (1080, 1920)


def test_story_video_gets_its_text_drawn_on(tmp_path):
    src = video(tmp_path / "v.mp4", size=(180, 320), seconds=1.5)
    plain = prepare(PostType.STORY, tmp_path / "o1", file=src, limits=SMALL)
    assert plain.request.file == src
    r = prepare(PostType.STORY, tmp_path / "o2", file=src, title="Hello", limits=SMALL)
    info = probe(r.request.file)
    assert (info.width, info.height, info.vcodec, info.acodec) == (180, 320, "h264", "aac")
    assert r.request.title == "" and not list((tmp_path / "o2").glob("*.png"))


def test_quote_story_with_text_drops_the_watermark(tmp_path, monkeypatch):
    import itposts.prepare as prep

    seen = []
    real = prep.render_quote
    monkeypatch.setattr(prep, "render_quote", lambda *a, **k: seen.append(k["brand"]) or real(*a, **k))
    prepare(PostType.STORY, tmp_path, quote="Go.", brand=Brand("AB", watermark="Follow"))
    prepare(PostType.STORY, tmp_path, quote="Go.", brand=Brand("AB", watermark="Follow"), title="Hi")
    prepare(PostType.PHOTO, tmp_path, quote="Go.", brand=Brand("AB", watermark="Follow"), title="Hi")
    assert [b.watermark for b in seen] == ["Follow", "", "Follow"]
