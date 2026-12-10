"""Schedule screen: weekly posting times and one-off posts, their dialogs and checks."""

from datetime import datetime, timedelta

import pytest
from media_factory import photo
from PySide6.QtCore import QDate, Qt

from itposts import db
from itposts.app.base import empty_hint
from itposts.app.context import AppContext
from itposts.app.schedule import FixedDialog, ScheduleScreen, SlotDialog, days_text, empty_warning, kinds_text
from itposts.db import ItemKind, PostType
from itposts.library import library_dir


class Env:
    def __init__(self, tmp_path, qtbot):
        self.tmp, self.qtbot = tmp_path, qtbot
        self.store = db.open_db(tmp_path / "t.db")
        self.answers: list = []
        self.asked: list[str] = []
        self.told: list[str] = []

    def setup(self):
        self.page = self.store.add_page("111", "Ahmad Hussain")
        self.page2 = self.store.add_page("222", "Second Page")
        self.q = self.store.add_queue("Motivation")
        self.photo = self.store.add_item(ItemKind.IMAGE, file_path=str(self.tmp / "a.jpg"), queue_id=self.q)
        self.quote = self.store.add_item(ItemKind.QUOTE, text="Keep going", queue_id=self.q)
        return self

    def screen(self) -> ScheduleScreen:
        s = ScheduleScreen(self.store, AppContext(db_path=self.tmp / "t.db"))
        self.qtbot.addWidget(s)
        s.ask = lambda title, text: (self.asked.append(text), self.answers.pop(0))[1]
        s.tell = lambda title, text: self.told.append(text)
        s.slot_dialog = lambda slot=None: self.answers.pop(0)
        s.fixed_dialog = lambda fixed=None: self.answers.pop(0)
        s.show()
        return s

    def cells(self, table, row):
        return [table.item(row, c).text() for c in range(table.columnCount())]


@pytest.fixture
def env(tmp_path, qtbot):
    e = Env(tmp_path, qtbot)
    yield e
    e.store.close()


def slot_values(env, **kw):
    v = {"name": "", "weekdays": ["mon", "wed", "fri"], "time": "09:00", "post_type": PostType.PHOTO,
         "queue_id": env.q, "page_ids": [env.page]}
    v.update(kw)
    return v


# ---------------------------------------------------------------- helpers


def test_days_and_kinds_in_words():
    assert days_text(["mon", "tue", "wed", "thu", "fri", "sat", "sun"]) == "Every day"
    assert days_text(["fri", "mon", "tue", "wed", "thu"]) == "Weekdays (Mon–Fri)"
    assert days_text(["sat", "sun"]) == "Weekends"
    assert days_text(["wed", "mon"]) == "Mon, Wed"
    assert kinds_text(PostType.REEL) == "videos"
    assert kinds_text(PostType.STORY) == "photos, videos or quotes"


def test_empty_warning(env):
    env.setup()
    assert empty_warning(env.store, env.q, PostType.PHOTO) == ""
    w = empty_warning(env.store, env.q, PostType.REEL)
    assert "“Motivation” has nothing a Reel can use (videos)" in w and "It has 1 photo, 1 quote waiting." in w
    env.store.add_queue("Empty")
    assert "It's empty." in empty_warning(env.store, env.store.find_queue("Empty"), PostType.PHOTO)


# ---------------------------------------------------------------- screen: weekly times


def test_nothing_connected_yet(env):
    s = env.screen()
    assert "Connect a Facebook Page first" in s.note.text()
    assert not s.add_slot_button.isEnabled() and not s.add_fixed_button.isEnabled()
    env.store.add_page("1", "P")
    s.refresh()
    assert "Make a queue" in s.note.text() and not s.add_slot_button.isEnabled()
    assert s.add_fixed_button.isEnabled()          # a one-off post can be new content


def test_add_edit_turn_off_and_delete_a_weekly_time(env):
    env.setup()
    s = env.screen()
    assert s.note.isHidden() and "No weekly posting times yet" in empty_hint(s.slots)
    assert "No one-off posts planned" in empty_hint(s.fixed)
    env.answers = [slot_values(env, name="Morning")]
    s.add_slot_button.click()
    [slot] = env.store.list_slots()
    assert (slot.weekdays, slot.time, slot.post_type, slot.page_ids, slot.name) == (
        ["mon", "wed", "fri"], "09:00", PostType.PHOTO, [env.page], "Morning")
    assert env.cells(s.slots, 0)[1:] == ["Mon, Wed, Fri", "09:00", "Photo post", "Motivation",
                                         "Ahmad Hussain", "Morning", "2"]
    assert s.slots.item(0, 0).checkState() == Qt.CheckState.Checked
    assert s.edit_slot_button.isEnabled()          # the new one is selected

    env.answers = [slot_values(env, weekdays=list(db.WEEKDAYS), time="17:30", post_type=PostType.STORY,
                               page_ids=[env.page, env.page2])]
    s.edit_slot_button.click()
    slot = env.store.get_slot(slot.id)
    assert (slot.time, slot.post_type, slot.page_ids) == ("17:30", PostType.STORY, [env.page, env.page2])
    row = env.cells(s.slots, 0)
    assert row[1] == "Every day" and row[5] == "Ahmad Hussain, Second Page"
    assert len(env.store.list_slots()) == 1

    s.toggle_slot_button.click()                   # off with the button...
    assert not env.store.get_slot(slot.id).enabled and s.toggle_slot_button.text() == "Turn on"
    s.slots.item(0, 0).setCheckState(Qt.CheckState.Checked)   # ...on with the tick box
    assert env.store.get_slot(slot.id).enabled

    env.answers = [False]
    s.delete_slot_button.click()
    assert len(env.store.list_slots()) == 1 and "Every day at 17:30, Story" in env.asked[-1]
    env.answers = [True]
    s.delete_slot_button.click()
    assert env.store.list_slots() == [] and s.slots.rowCount() == 0


def test_warns_when_the_queue_has_nothing_that_type_can_use(env):
    env.setup()
    s = env.screen()
    env.answers = [slot_values(env, post_type=PostType.REEL), False]     # not saved
    s.add_slot_button.click()
    assert env.store.list_slots() == [] and "nothing a Reel can use" in env.asked[-1]
    env.answers = [slot_values(env, post_type=PostType.REEL), True]      # saved anyway
    s.add_slot_button.click()
    assert len(env.store.list_slots()) == 1
    assert env.cells(s.slots, 0)[7] == "0 – add some!"


def test_cancelled_dialog_changes_nothing(env):
    env.setup()
    s = env.screen()
    env.answers = [None]
    s.add_slot_button.click()
    assert env.store.list_slots() == []


# ---------------------------------------------------------------- the weekly-time dialog


def test_slot_dialog_every_day_and_checks(env, qtbot):
    env.setup()
    d = SlotDialog(None, env.store)
    qtbot.addWidget(d)
    assert d.every_day.isChecked() and all(cb.isChecked() for cb in d.days.values())
    assert [d.post_type.itemText(i) for i in range(d.post_type.count())] == [
        "Photo post", "Reel", "Feed video", "Story", "Text post"]
    assert d.minute.count() == 12 and d.minute.itemText(1) == "05"
    d.days["sun"].setChecked(False)
    assert not d.every_day.isChecked()
    d.every_day.click()                            # ticks every day again
    assert all(cb.isChecked() for cb in d.days.values())
    d.every_day.click()
    assert d.problem() == "Tick at least one day."
    d.days["tue"].setChecked(True)
    d.pages.set_chosen([])
    assert d.problem() == "Tick at least one Page."
    d.pages.set_chosen([env.page2])
    d.hour.setCurrentText("18")
    d.minute.setCurrentText("45")
    d.post_type.setCurrentIndex(1)                 # Reel: nothing to use in that queue
    assert "nothing a Reel can use" in d.warning.text()
    d.post_type.setCurrentIndex(0)
    assert d.warning.text() == ""
    assert d.problem() == ""
    assert d.values() == {"name": "", "weekdays": ["tue"], "time": "18:45", "post_type": PostType.PHOTO,
                          "queue_id": env.q, "page_ids": [env.page2]}


def test_slot_dialog_shows_an_existing_time(env, qtbot):
    env.setup()
    sid = env.store.add_slot(["sat", "sun"], "17:47", PostType.STORY, env.q, [env.page2], name="Weekend")
    d = SlotDialog(None, env.store, env.store.get_slot(sid))
    qtbot.addWidget(d)
    assert not d.every_day.isChecked()
    v = d.values()
    assert (v["weekdays"], v["time"], v["post_type"], v["page_ids"], v["name"]) == (
        ["sat", "sun"], "17:47", PostType.STORY, [env.page2], "Weekend")


def test_switched_off_pages_start_unticked(env, qtbot):
    env.setup()
    env.store.set_page_enabled(env.page2, False)
    d = SlotDialog(None, env.store)
    qtbot.addWidget(d)
    assert d.pages.chosen() == [env.page]
    assert "switched off" in d.pages.boxes[env.page2].text()


# ---------------------------------------------------------------- one-off posts


NOW = datetime(2026, 12, 10, 14, 20)


def fixed_dialog(env, qtbot, fixed=None):
    d = FixedDialog(None, env.store, fixed, now=NOW)
    qtbot.addWidget(d)
    return d


def test_fixed_dialog_from_a_queue(env, qtbot):
    env.setup()
    d = fixed_dialog(env, qtbot)
    assert d.when() == datetime(2026, 12, 10, 15, 0)            # the next whole hour
    assert d.from_queue.isChecked()
    assert d.queue_item.count() == 2                             # photo and quote can be photo posts
    d.post_type.setCurrentIndex(d.post_type.findData(PostType.REEL))
    assert d.queue_item.currentData() is None and "nothing here a Reel can use" in d.queue_item.currentText()
    assert d.problem() == "Pick something from the queue."
    d.post_type.setCurrentIndex(d.post_type.findData(PostType.STORY))
    d.queue_item.setCurrentIndex(1)
    assert d.problem() == ""
    v = d.values()
    assert v == {"run_at": datetime(2026, 12, 10, 15, 0), "post_type": PostType.STORY,
                 "page_ids": [env.page, env.page2], "item_id": env.quote}
    d.hour.setCurrentText("14")
    d.minute.setCurrentText("15")
    assert d.problem() == "Pick a time that's still to come."
    d.date.setDate(QDate(2026, 12, 25))
    assert d.problem() == ""


def test_fixed_dialog_new_text_and_wrong_type(env, qtbot):
    env.setup()
    d = fixed_dialog(env, qtbot)
    d.new_text.setChecked(True)
    assert not d.queue.isEnabled() and d.text.isEnabled()
    assert d.problem() == "Write the text first."
    d.text.setPlainText("Open on Sunday")
    assert "can't be posted as a Photo post" in d.problem()
    d.post_type.setCurrentIndex(d.post_type.findData(PostType.TEXT))
    d.title.setText("News")
    assert d.problem() == ""
    assert d.values()["new"] == {"kind": ItemKind.TEXT, "file": None, "text": "Open on Sunday",
                                 "title": "News", "description": ""}
    d.new_file.setChecked(True)
    assert d.problem() == "Choose a photo or video file."
    d.pick_file = lambda: env.tmp / "clip.mp4"
    d.file_button.click()
    assert d.file_label.text() == "clip.mp4" and d.values()["new"]["kind"] == ItemKind.VIDEO


def test_fixed_dialog_editing_keeps_the_content(env, qtbot):
    env.setup()
    fid = env.store.add_fixed_post(env.quote, PostType.PHOTO, "2026-12-24T18:00", [env.page])
    d = fixed_dialog(env, qtbot, env.store.get_fixed_post(fid))
    assert [d.post_type.itemData(i) for i in range(d.post_type.count())] == [PostType.PHOTO, PostType.STORY]
    assert d.when() == datetime(2026, 12, 24, 18, 0) and d.pages.chosen() == [env.page]
    assert d.values() == {"run_at": datetime(2026, 12, 24, 18, 0), "post_type": PostType.PHOTO,
                          "page_ids": [env.page]}


def test_one_off_posts_on_the_screen(env):
    env.setup()
    s = env.screen()
    when = (datetime.now() + timedelta(days=2)).replace(hour=18, minute=0, second=0, microsecond=0)
    env.answers = [{"run_at": when, "post_type": PostType.PHOTO, "page_ids": [env.page],
                    "item_id": env.quote}]
    s.add_fixed_button.click()
    [fp] = env.store.list_fixed_posts()
    assert (fp.item_id, fp.post_type) == (env.quote, PostType.PHOTO)
    row = env.cells(s.fixed, 0)
    assert row[0] == f"{when:%a %d %b %Y}, 18:00" and row[1:] == ["Photo post", "Quote:  Keep going",
                                                                   "Ahmad Hussain"]
    # kept for this post: weekly times won't take it
    assert env.store.next_item(env.q, PostType.PHOTO).id == env.photo
    assert env.store.remaining(env.q, PostType.PHOTO) == 1

    env.answers = [{"run_at": when + timedelta(hours=1), "post_type": PostType.STORY,
                    "page_ids": [env.page2]}]
    s.edit_fixed_button.click()
    fp = env.store.get_fixed_post(fp.id)
    assert (fp.run_at, fp.post_type, fp.page_ids) == (f"{when:%Y-%m-%d}T19:00", PostType.STORY, [env.page2])

    env.answers = [True]
    s.cancel_fixed_button.click()
    assert env.store.list_fixed_posts() == [] and s.fixed.rowCount() == 0
    assert env.store.get_item(env.quote) is not None             # queue content stays in its queue


def test_new_content_for_a_one_off_post(env, tmp_path):
    env.setup()
    s = env.screen()
    when = datetime.now() + timedelta(days=1)
    env.answers = [{"run_at": when, "post_type": PostType.TEXT, "page_ids": [env.page],
                    "new": {"kind": ItemKind.TEXT, "file": None, "text": "Closed today", "title": "",
                            "description": ""}}]
    s.add_fixed_button.click()
    [fp] = env.store.list_fixed_posts()
    item = env.store.get_item(fp.item_id)
    assert item.queue_id is None and item.text == "Closed today"        # in no queue: only for this post

    src = photo(tmp_path / "flyer.jpg")
    env.answers = [{"run_at": when, "post_type": PostType.STORY, "page_ids": [env.page],
                    "new": {"kind": ItemKind.IMAGE, "file": src, "text": None, "title": "Sale",
                            "description": ""}}]
    s.add_fixed_button.click()
    env.qtbot.waitUntil(lambda: s.adding == 0, timeout=10000)
    assert len(env.store.list_fixed_posts()) == 2
    copy = env.store.get_item(env.store.list_fixed_posts()[-1].item_id)
    assert copy.title == "Sale" and copy.file_path.startswith(str(library_dir()))

    # cancelling removes content made only for it, library copy included
    s.fixed.selectRow(1)
    env.answers = [True]
    s.cancel_fixed_button.click()
    assert env.store.get_item(copy.id) is None
    assert not (library_dir() / copy.file_path.split("/")[-1].split("\\")[-1]).exists()


def test_a_one_off_post_being_posted_cant_be_changed(env):
    env.setup()
    s = env.screen()
    when = datetime.now() + timedelta(days=1)
    fid = env.store.add_fixed_post(env.quote, PostType.PHOTO, when.replace(second=0, microsecond=0),
                                   [env.page])
    env.store.create_job(f"fixed:{fid}", "fixed", fid, when, PostType.PHOTO, env.quote, [env.page])
    s.refresh()
    s.fixed.selectRow(0)
    s.edit_fixed_button.click()
    assert "being posted right now" in env.told[-1]
    env.answers = [True]
    s.cancel_fixed_button.click()
    assert "Couldn't cancel it" in env.told[-1]
    assert env.store.get_fixed_post(fid).status == "pending"


# ---------------------------------------------------------------- database


def test_update_slot_and_fixed_post_checks(env):
    env.setup()
    sid = env.store.add_slot(["mon"], "09:00", PostType.PHOTO, env.q, [env.page])
    with pytest.raises(ValueError, match="at least one page"):
        env.store.update_slot(sid, ["mon"], "09:00", PostType.PHOTO, env.q, [])
    with pytest.raises(ValueError, match="weekday"):
        env.store.update_slot(sid, [], "09:00", PostType.PHOTO, env.q, [env.page])
    fid = env.store.add_fixed_post(env.photo, PostType.PHOTO, "2030-01-01T09:00", [env.page])
    with pytest.raises(ValueError, match="can't be posted as reel"):
        env.store.update_fixed_post(fid, PostType.REEL, "2030-01-01T09:00", [env.page])
    assert env.store.cancel_fixed_post(fid) is None                       # queue item: kept
    assert env.store.get_fixed_post(fid).status == "cancelled"
    with pytest.raises(ValueError, match="can't be cancelled"):
        env.store.cancel_fixed_post(fid)
