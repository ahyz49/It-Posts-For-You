"""The Preview window and the Library's Preview button."""

from media_factory import photo, video

from itposts import db
from itposts.app.context import AppContext
from itposts.app.library_screen import LibraryScreen
from itposts.app.preview_dialog import BOX, PreviewDialog, preview_root
from itposts.db import Item, ItemKind, PostType


def item(kind, file=None, text=None, title="", description="") -> Item:
    return Item(1, ItemKind(kind), str(file) if file else None, text, title, description, 1, 0, None)


def dialog(qtbot, it, post_type=None, **kw) -> PreviewDialog:
    d = PreviewDialog(None, it, post_type, options=dict, root=kw.pop("root", None), **kw)
    qtbot.addWidget(d)
    d.show()
    return d


def wait(qtbot, d):
    qtbot.waitUntil(lambda: not d.working, timeout=20000)


def test_photo_offers_photo_post_and_story_and_shows_the_picture(qtbot, tmp_path):
    src = photo(tmp_path / "p.jpg", size=(1200, 900))
    d = dialog(qtbot, item("image", src, title="Hello"), page_name="Ahmad Hussain")
    assert [d.types.itemText(i) for i in range(d.types.count())] == ["Photo post", "Story"]
    assert d.working
    wait(qtbot, d)
    assert d.page_label.text() == "Ahmad Hussain"
    assert d.text.text() == "Hello" and not d.text.isHidden()
    pm = d.picture.pixmap()
    assert not pm.isNull() and pm.width() <= BOX.width() and pm.height() <= BOX.height()
    assert d.picture_note.text() == "Size: 1200 × 900"
    assert d.changes.text() == "Nothing: it's posted just as it is."

    d.types.setCurrentIndex(1)                       # Story
    assert d.post_type == PostType.STORY
    wait(qtbot, d)
    assert d.preview.size == (1080, 1920) and d.picture_note.text() == "Size: 1080 × 1920"
    assert d.text.isHidden()                         # a Story has no post text: it's drawn on
    assert "Drew the title and description on the Story." in d.changes.text()
    pm = d.picture.pixmap()
    assert abs(pm.width() / pm.height() - 9 / 16) < 0.01


def test_starts_on_the_post_type_asked_for(qtbot, tmp_path):
    src = video(tmp_path / "v.mp4", size=(640, 360), seconds=1)
    d = dialog(qtbot, item("video", src, title="Tour", description="New shop"), PostType.VIDEO)
    assert [d.types.itemText(i) for i in range(d.types.count())] == ["Reel", "Feed video", "Story"]
    assert d.post_type == PostType.VIDEO
    wait(qtbot, d)
    assert d.video_title.text() == "Tour" and d.text.text() == "New shop"
    assert d.picture_note.text() == "Size: 640 × 360\nLength: 0:01"
    assert "frame" in d.notes.text()


def test_text_post_has_no_picture(qtbot):
    d = dialog(qtbot, item("text", text="Good morning", title="Hi"))
    wait(qtbot, d)
    assert d.text.text() == "Hi\n\nGood morning"
    assert d.picture.isHidden() and d.picture_note.isHidden() and d.facts_title.isHidden()


def test_a_problem_is_shown_in_the_window(qtbot, tmp_path):
    d = dialog(qtbot, item("image", tmp_path / "gone.jpg"))
    wait(qtbot, d)
    assert d.preview is None and "missing" in d.error_text
    assert d.error.text().startswith("Can't show this as a Photo post. The file is missing")
    assert d.picture.pixmap().isNull()


def test_only_the_latest_choice_is_shown(qtbot, tmp_path):
    src = photo(tmp_path / "p.jpg", size=(1200, 900))
    d = dialog(qtbot, item("image", src))
    d.types.setCurrentIndex(1)                       # changed before the first one finished
    wait(qtbot, d)
    qtbot.wait(300)                                  # the older answer may still arrive: ignored
    assert d.preview.post_type == PostType.STORY and d.preview.size == (1080, 1920)


def test_closing_removes_its_files_even_while_working(qtbot, tmp_path):
    src = photo(tmp_path / "p.jpg", size=(1600, 900))
    d = dialog(qtbot, item("image", src), PostType.STORY, root=tmp_path / "previews")
    work = d.work
    assert work.parent == tmp_path / "previews"
    d.reject()                                       # closed at once; the preview may still be
    qtbot.waitUntil(lambda: d.pending == 0, timeout=20000)   # writing there; when its answer comes,
    assert not work.exists()                         # what it wrote meanwhile is removed too

    d = dialog(qtbot, item("image", src), PostType.STORY, root=tmp_path / "previews")
    wait(qtbot, d)
    assert d.preview.picture.is_relative_to(d.work)
    d.accept()
    assert not d.work.exists()


def test_default_folder_is_inside_the_app_folder():
    assert preview_root().name == "preview" and preview_root().parent.name == "media"


# ---------------------------------------------------------------- the Library's button


def test_library_preview_button(qtbot, tmp_path):
    store = db.open_db(tmp_path / "t.db")
    try:
        page = store.add_page("1", "Ahmad Hussain")
        q = store.add_queue("Clips")
        store.add_slot(["mon"], "09:00", PostType.VIDEO, q, [page])
        vid = store.add_item(ItemKind.VIDEO, file_path=str(tmp_path / "v.mp4"), queue_id=q)
        s = LibraryScreen(store, AppContext(db_path=tmp_path / "t.db"))
        qtbot.addWidget(s)
        shown = []
        s.show_preview = lambda it, pt: shown.append((it.id, pt))
        s.show()
        assert not s.preview_button.isEnabled()
        s.items.setCurrentRow(0)
        assert s.preview_button.isEnabled()
        s.preview_button.click()
        assert shown == [(vid, PostType.VIDEO)]      # starts as the queue's slots post it
        assert s._page_name() == "Ahmad Hussain"

        txt = store.add_item(ItemKind.QUOTE, text="Keep going", queue_id=q)
        s._load_items(select=txt)
        s.preview_button.click()
        assert shown[-1] == (txt, None)               # the slot posts videos; a quote can't be one
    finally:
        store.close()
