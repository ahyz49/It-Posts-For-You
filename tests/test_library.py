"""The library behind the Library screen: DB additions, copying files in, thumbnails."""

from datetime import datetime

import pytest
from media_factory import photo, video
from PIL import Image

from itposts import db
from itposts.db import ItemKind, PostType
from itposts.library import LibraryError, copy_in, forget_file, library_dir
from itposts.thumbs import thumbnail, thumbs_dir


@pytest.fixture
def store(tmp_path):
    s = db.open_db(tmp_path / "t.db")
    yield s
    s.close()


def texts(store, q):
    return [i.text for i in store.list_items(q)]


def fill(store, n=4, name="Q"):
    q = store.add_queue(name)
    ids = [store.add_item(ItemKind.TEXT, text=f"t{i}", queue_id=q) for i in range(1, n + 1)]
    return q, ids


def test_rename_queue(store):
    q, _ = fill(store)
    other = store.add_queue("Other")
    store.rename_queue(q, "  Motivation ")
    assert dict(store.list_queues())[q] == "Motivation"
    with pytest.raises(ValueError, match="already a queue"):
        store.rename_queue(q, "other")             # names are case-insensitive
    with pytest.raises(ValueError):
        store.rename_queue(q, "   ")
    store.rename_queue(other, "OTHER")             # changing only the case of its own name is fine
    assert dict(store.list_queues())[other] == "OTHER"


def test_reorder(store):
    q, (a, b, c, d) = fill(store)
    store.move_item(d, 0)
    assert texts(store, q) == ["t4", "t1", "t2", "t3"]
    store.move_item(d, 99)                         # past the end: last
    assert texts(store, q) == ["t1", "t2", "t3", "t4"]
    store.set_order(q, [c, a])                     # missing ones keep their order, after
    assert texts(store, q) == ["t3", "t1", "t2", "t4"]
    store.mark_used(c)
    store.move_item(c, 3)                          # used items don't move
    assert texts(store, q) == ["t1", "t2", "t4"]
    assert store.next_item(q, PostType.TEXT).text == "t1"


def test_update_item(store):
    q, (a, *_) = fill(store)
    store.update_item(a, title="T", description="D")
    store.update_item(a, text="new")
    it = store.get_item(a)
    assert (it.text, it.title, it.description) == ("new", "T", "D")


def test_counts_and_used(store):
    q, (a, b, *_) = fill(store, 3)
    store.add_item(ItemKind.IMAGE, file_path="x.jpg", queue_id=q)
    store.mark_used(a)
    assert store.queue_counts(q) == {ItemKind.TEXT: 2, ItemKind.IMAGE: 1}
    assert [i.id for i in store.used_items(q)] == [a]


def test_delete_queue_keeps_history_and_busy_items(store):
    q, (a, b, c, d) = fill(store)
    page = store.add_page("1", "P")
    slot = store.add_slot(["mon"], "09:00", PostType.TEXT, q, [page])
    store.mark_used(a)                                         # already posted: kept
    store.create_job("slot:x", "slot", slot, datetime(2027, 1, 4, 9), PostType.TEXT, b, [page],
                     use_item=True)                            # being posted: kept
    store.add_fixed_post(c, PostType.TEXT, datetime(2030, 1, 1, 9), [page])   # planned: kept
    pic = store.add_item(ItemKind.IMAGE, file_path="lib/pic.jpg", queue_id=q)
    assert store.queue_slots(q) == [slot]
    files = store.delete_queue(q)
    assert files == ["lib/pic.jpg"]
    assert store.list_queues() == [] and store.list_slots() == []
    assert store.get_item(d) is None and store.get_item(pic) is None
    for kept in (a, b, c):
        assert store.get_item(kept) is not None and store.get_item(kept).queue_id is None
    assert store.item_busy(b) and store.item_busy(c) and not store.item_busy(a)


def test_copy_in_and_forget_file(store, tmp_path):
    src = photo(tmp_path / "Holiday.JPG")
    dest = copy_in(src)
    assert dest.parent == library_dir() and dest.suffix == ".jpg" and dest.name.startswith("Holiday-")
    assert copy_in(src) == dest                    # the same file is stored once
    with pytest.raises(LibraryError, match="missing"):
        copy_in(tmp_path / "nope.jpg")
    (tmp_path / "notes.txt").write_text("hi")
    with pytest.raises(LibraryError, match="isn't a photo or video"):
        copy_in(tmp_path / "notes.txt")

    a = store.add_item(ItemKind.IMAGE, file_path=str(dest), queue_id=store.add_queue("Q"))
    assert not forget_file(store, str(dest))       # still used
    store.delete_item(a)
    assert forget_file(store, str(dest)) and not dest.exists()
    assert not forget_file(store, str(src)) and src.exists()   # never outside the library


def test_photo_thumbnail(tmp_path):
    src = photo(tmp_path / "big.jpg", size=(1600, 900))
    out = thumbnail(src)
    assert out.parent == thumbs_dir()
    with Image.open(out) as im:
        assert max(im.size) == 192 and im.size[0] > im.size[1]
    assert thumbnail(src) == out                   # cached
    with pytest.raises(Exception, match="isn't a picture"):
        thumbnail(tmp_path.joinpath("bad.png").write_bytes(b"nope") and tmp_path / "bad.png")


def test_video_thumbnail_has_a_play_sign(tmp_path):
    src = video(tmp_path / "clip.mp4", size=(320, 568), seconds=1.0)
    out = thumbnail(src)
    with Image.open(out) as im:
        assert max(im.size) == 192 and im.size[1] > im.size[0]
        w, h = im.size
        assert im.convert("RGB").getpixel((w // 2, h // 2))[0] > 200   # the white play triangle
