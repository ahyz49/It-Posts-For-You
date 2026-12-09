"""Previews: the picture is what will be posted, at the size it will be posted."""

import os
import time

import pytest
from media_factory import photo, video
from PIL import Image, ImageChops

from itposts.cards import Brand
from itposts.db import Item, ItemKind, PostType
from itposts.media import MediaError
from itposts.preview import CHOICES, choices, clean_old, join, length_text, make_preview


def item(kind, file=None, text=None, title="", description="", queue_id=1) -> Item:
    return Item(1, ItemKind(kind), str(file) if file else None, text, title, description, queue_id, 0, None)


def size_of(path):
    with Image.open(path) as img:
        return img.size


def test_choices_follow_what_each_kind_can_be_posted_as():
    assert choices(ItemKind.IMAGE) == [PostType.PHOTO, PostType.STORY]
    assert choices(ItemKind.VIDEO) == [PostType.REEL, PostType.VIDEO, PostType.STORY]
    assert choices(ItemKind.TEXT) == [PostType.TEXT]
    assert choices(ItemKind.QUOTE) == [PostType.PHOTO, PostType.STORY]
    assert set(CHOICES) == set(ItemKind)


def test_text_post_shows_the_text_with_the_title_on_top(tmp_path):
    p = make_preview(item("text", text="Hello all", title="News", description="More below"),
                     PostType.TEXT, tmp_path)
    assert p.picture is None and p.changes == []
    assert p.text == "News\n\nHello all\n\nMore below"


def test_photo_that_needs_nothing_is_posted_as_it_is(tmp_path):
    src = photo(tmp_path / "ok.jpg", size=(800, 600))
    p = make_preview(item("image", src, title="Sunset", description="At the beach"), PostType.PHOTO,
                     tmp_path / "out")
    assert p.picture == src and p.size == (800, 600) and p.changes == []
    assert p.text == "Sunset\n\nAt the beach"
    assert p.notes == []


def test_photo_converted_for_the_feed(tmp_path):
    src = photo(tmp_path / "a.webp", size=(900, 700), fmt="WEBP")
    p = make_preview(item("image", src), PostType.PHOTO, tmp_path / "out")
    assert p.picture != src and p.picture.suffix == ".jpg" and size_of(p.picture) == (900, 700)
    assert any("JPEG" in c for c in p.changes)


@pytest.mark.parametrize("size", [(1600, 900), (600, 1000), (1080, 1920)])
def test_photo_story_is_always_1080x1920(tmp_path, size):
    src = photo(tmp_path / "s.jpg", size=size)
    p = make_preview(item("image", src, title="Big news"), PostType.STORY, tmp_path / "out")
    assert size_of(p.picture) == (1080, 1920) == p.size
    assert p.text == ""                                 # drawn on the picture instead
    assert "drew the title and description on the Story" in p.changes


def test_quote_card_feed_and_story_sizes(tmp_path):
    q = item("quote", text="Small steps every day.", title="Monday")
    feed = make_preview(q, PostType.PHOTO, tmp_path / "feed", brand=Brand("AB"))
    assert size_of(feed.picture) == (1080, 1350) and feed.text == "Monday"
    assert feed.changes[0] == "made a quote card (1080x1350)"
    story = make_preview(q, PostType.STORY, tmp_path / "story")
    assert size_of(story.picture) == (1080, 1920) and story.text == ""


def test_landscape_video_as_a_reel_gives_a_9_16_frame(tmp_path):
    src = video(tmp_path / "wide.mp4", size=(640, 360), seconds=2)
    p = make_preview(item("video", src, title="Behind the scenes", description="Day one"),
                     PostType.REEL, tmp_path / "out")
    assert size_of(p.picture) == (1080, 1920) == p.size
    assert any("blurred 9:16" in c for c in p.changes)
    assert any("lengthened" in c for c in p.changes) and p.seconds == 3
    assert p.text == "Behind the scenes\n\nDay one"
    assert "frame" in p.notes[0]


def test_feed_video_keeps_its_shape_and_its_title_field(tmp_path):
    src = video(tmp_path / "wide.mp4", size=(640, 360), seconds=1)
    p = make_preview(item("video", src, title="Tour", description="Our new shop"), PostType.VIDEO,
                     tmp_path / "out")
    assert size_of(p.picture) == (640, 360) and p.changes == []
    assert (p.video_title, p.text) == ("Tour", "Our new shop")
    assert p.seconds == pytest.approx(1, abs=0.1)


def test_video_story_has_the_text_drawn_on_the_frame(tmp_path):
    src = video(tmp_path / "tall.mp4", size=(360, 640), seconds=1)
    plain = make_preview(item("video", src), PostType.STORY, tmp_path / "a")
    titled = make_preview(item("video", src, title="New in store"), PostType.STORY, tmp_path / "b")
    assert size_of(titled.picture) == (1080, 1920)
    assert "drew the title and description on the Story" in titled.changes and titled.text == ""
    with Image.open(plain.picture) as a, Image.open(titled.picture) as b:
        diff = ImageChops.difference(a.convert("L"), b.convert("L")).point(lambda v: 255 if v > 40 else 0)
    box = diff.getbbox()
    assert box is not None and box[1] > 1920 // 3       # drawn, and only in the lower part


def test_kinds_that_cant_be_posted_that_way_are_refused(tmp_path):
    src = photo(tmp_path / "a.jpg")
    with pytest.raises(MediaError, match="photo can't be posted as a Reel"):
        make_preview(item("image", src), PostType.REEL, tmp_path / "out")
    with pytest.raises(MediaError, match="quote can't be posted as a Feed video"):
        make_preview(item("quote", text="x"), PostType.VIDEO, tmp_path / "out")


def test_a_missing_file_says_so(tmp_path):
    with pytest.raises(MediaError, match="missing"):
        make_preview(item("image", tmp_path / "gone.jpg"), PostType.PHOTO, tmp_path / "out")
    with pytest.raises(MediaError, match="missing"):
        make_preview(item("video", tmp_path / "gone.mp4"), PostType.REEL, tmp_path / "out")


def test_helpers(tmp_path):
    assert join("A", " ", "B\n") == "A\n\nB"
    assert length_text(75.4) == "1:15" and length_text(3) == "0:03"
    old, new = tmp_path / "preview-old", tmp_path / "preview-new"
    old.mkdir()
    new.mkdir()
    (old / "x.jpg").write_bytes(b"x")
    past = time.time() - 7200
    os.utime(old, (past, past))
    clean_old(tmp_path)
    assert not old.exists() and new.exists()
    clean_old(tmp_path / "nothing-here")          # no folder: nothing to do
