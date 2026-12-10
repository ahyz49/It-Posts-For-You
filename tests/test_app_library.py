"""Library screen: queues, adding (buttons and drag-and-drop), editing, reordering, deleting."""

from pathlib import Path

import pytest
from media_factory import photo, video
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent

from itposts import db
from itposts.app.base import empty_hint
from itposts.app.context import AppContext
from itposts.app.library_screen import ID, LibraryScreen, counts_text, describe
from itposts.db import ItemKind, PostType
from itposts.library import library_dir


class Env:
    def __init__(self, tmp_path, qtbot):
        self.tmp = tmp_path
        self.store = db.open_db(tmp_path / "t.db")
        self.qtbot = qtbot
        self.answers: list = []                 # what the next dialogs answer
        self.asked: list[str] = []
        self.told: list[str] = []

    def screen(self) -> LibraryScreen:
        s = LibraryScreen(self.store, AppContext(db_path=self.tmp / "t.db"))
        self.qtbot.addWidget(s)
        s.ask = lambda title, text: (self.asked.append(text), self.answers.pop(0))[1]
        s.tell = lambda title, text: self.told.append(text)
        s.ask_text = lambda title, label, value="": self.answers.pop(0)
        s.item_dialog = lambda kind, item=None: self.answers.pop(0)
        s.show()
        return s

    def rows(self, lst):
        return [lst.item(i).text() for i in range(lst.count())]

    def wait_added(self, s):
        self.qtbot.waitUntil(lambda: s.adding == 0, timeout=10000)
        self.qtbot.waitUntil(lambda: not s._making, timeout=20000)   # thumbnails done too


@pytest.fixture
def env(tmp_path, qtbot):
    e = Env(tmp_path, qtbot)
    yield e
    e.store.close()


def test_no_queues_yet(env):
    s = env.screen()
    assert "New queue" in empty_hint(s.queues)
    assert not s.add_files_button.isEnabled() and not s.delete_queue_button.isEnabled()


def test_make_rename_and_delete_queues(env):
    s = env.screen()
    env.answers = ["Motivation"]
    s.new_queue_button.click()
    assert [n for _, n in env.store.list_queues()] == ["Motivation"]
    assert "Motivation\nempty" in env.rows(s.queues)
    env.answers = ["motivation"]                    # duplicate (any case): refused
    s.new_queue_button.click()
    assert "already a queue" in env.told[-1] and len(env.store.list_queues()) == 1
    env.answers = ["Daily quotes"]
    s.rename_button.click()
    assert s.queue_title.text() == "Daily quotes"

    q = s.queue_id
    page = env.store.add_page("1", "P")
    env.store.add_slot(["mon"], "09:00", PostType.TEXT, q, [page])
    env.store.add_item(ItemKind.TEXT, text="hi", queue_id=q)
    env.answers = [False]
    s.delete_queue_button.click()
    assert "1 weekly posting time" in env.asked[-1] and len(env.store.list_queues()) == 1
    env.answers = [True]
    s.delete_queue_button.click()
    assert env.store.list_queues() == [] and env.store.list_slots() == []
    assert s.queue_id is None


def test_add_text_and_quote_then_edit(env):
    q = env.store.add_queue("Q")
    s = env.screen()
    assert s.queue_id == q
    env.answers = [{"text": "Keep going", "title": "", "description": ""},
                   {"text": "Small steps.", "title": "Monday", "description": "A thought"}]
    s.add_text_button.click()
    s.add_quote_button.click()
    assert env.rows(s.items) == ["1.  Text:  Keep going",
                                 "2.  Quote:  Small steps.\nTitle: Monday   Description: A thought"]
    assert s.items.currentRow() == 1               # the new one is selected
    env.answers = [None]                           # cancelled: nothing changes
    s.edit_button.click()
    env.answers = [{"text": "Small steps, every day.", "title": "", "description": ""}]
    s.edit_button.click()
    assert env.rows(s.items)[1] == "2.  Quote:  Small steps, every day."
    assert "1 text, 1 quote waiting" in env.rows(s.queues)[0]


def test_add_files_with_the_button_copies_them_and_makes_thumbnails(env, qtbot):
    q = env.store.add_queue("Q")
    a = photo(env.tmp / "beach.jpg")
    b = video(env.tmp / "clip.mp4", seconds=1.0)
    (env.tmp / "notes.txt").write_text("x")
    s = env.screen()
    s.pick_files = lambda: [a, b, env.tmp / "notes.txt"]
    s.add_files_button.click()
    assert "Adding 3" in s.status.text()           # copied in the background
    env.wait_added(s)
    items = env.store.list_items(q)
    assert [i.kind for i in items] == [ItemKind.IMAGE, ItemKind.VIDEO]
    assert all(Path(i.file_path).parent == library_dir() for i in items)
    assert "Added 2. Skipped 1: notes.txt isn't a photo or video" in s.status.text()
    qtbot.waitUntil(lambda: len(s._icons) == 2 and not s._making, timeout=15000)   # thumbnails arrive later
    assert not s.items.item(0).icon().isNull()
    for icon in s._icons.values():                 # square tiles, so the text lines up
        size = icon.availableSizes()[0]
        assert size.width() == size.height()
    other = env.store.add_queue("Other")
    s.refresh()
    s.queues.setCurrentRow([s.queues.item(i).data(ID) for i in range(s.queues.count())].index(other))
    assert s.status.text() == ""                   # the "Added 2" message was about the other queue


def test_dropping_files_and_folders_from_file_explorer(env):
    q = env.store.add_queue("Q")
    folder = env.tmp / "pics"
    folder.mkdir()
    photo(folder / "b.png")
    photo(folder / "a.jpg")
    (folder / "readme.txt").write_text("x")
    single = photo(env.tmp / "single.jpg")
    s = env.screen()
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(str(folder)), QUrl.fromLocalFile(str(single))])
    event = QDropEvent(QPointF(10, 10), Qt.DropAction.CopyAction, md, Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier)
    s.items.dropEvent(event)
    env.wait_added(s)
    names = [Path(i.file_path).name.split("-")[0] for i in env.store.list_items(q)]
    assert names == ["a", "b", "single"]           # folder contents by name; its text file ignored


def test_reorder_with_buttons_and_drag(env):
    q = env.store.add_queue("Q")
    for t in ("one", "two", "three"):
        env.store.add_item(ItemKind.TEXT, text=t, queue_id=q)
    s = env.screen()
    s.items.setCurrentRow(0)
    assert not s.up_button.isEnabled()
    s.down_button.click()
    assert [i.text for i in env.store.list_items(q)] == ["two", "one", "three"]
    assert s.items.currentRow() == 1               # follows the item
    s.up_button.click()
    assert [i.text for i in env.store.list_items(q)] == ["one", "two", "three"]
    # a drag inside the list: the widget's new order is saved
    moved = s.items.takeItem(2)
    s.items.insertItem(0, moved)
    s.items.order_changed.emit()
    assert [i.text for i in env.store.list_items(q)] == ["three", "one", "two"]
    assert env.rows(s.items)[0] == "1.  Text:  three"


def test_delete_items_and_already_posted(env):
    q = env.store.add_queue("Q")
    a = env.store.add_item(ItemKind.TEXT, text="used one", queue_id=q)
    env.store.add_item(ItemKind.TEXT, text="waiting", queue_id=q)
    env.store.mark_used(a)
    s = env.screen()
    assert s.used.isHidden() and "(1)" in s.used_toggle.text()
    s.used_toggle.click()
    assert not s.used.isHidden() and "Posted" in env.rows(s.used)[0]

    s.items.setCurrentRow(0)
    env.answers = [True]
    s.delete_item_button.click()
    assert env.store.list_items(q) == []
    s.used.setCurrentRow(0)
    env.answers = [True]
    s.delete_used_button.click()
    assert "stays on Facebook" in env.asked[-1]
    assert env.store.used_items(q) == []


def test_an_item_being_posted_cant_be_deleted(env):
    q = env.store.add_queue("Q")
    page = env.store.add_page("1", "P")
    a = env.store.add_item(ItemKind.TEXT, text="planned", queue_id=q)
    from datetime import datetime
    env.store.add_fixed_post(a, PostType.TEXT, datetime(2030, 1, 1, 9), [page])
    s = env.screen()
    s.items.setCurrentRow(0)
    s.delete_item_button.click()
    assert "one-off post" in env.told[-1] and env.store.get_item(a) is not None


def test_deleting_a_photo_removes_its_library_copy(env):
    q = env.store.add_queue("Q")
    s = env.screen()
    s.add_files([photo(env.tmp / "x.jpg")])
    env.wait_added(s)
    path = Path(env.store.list_items(q)[0].file_path)
    assert path.exists()
    s.items.setCurrentRow(0)
    env.answers = [True]
    s.delete_item_button.click()
    assert not path.exists()


def test_helpers():
    assert counts_text({}) == "empty"
    assert counts_text({ItemKind.IMAGE: 2, ItemKind.QUOTE: 1}) == "2 photos, 1 quote waiting"
    from itposts.db import Item
    long = Item(1, ItemKind.TEXT, None, "x " * 100, "", "", 1, 1, None)
    assert describe(long).endswith("…")
    assert ID == Qt.ItemDataRole.UserRole
