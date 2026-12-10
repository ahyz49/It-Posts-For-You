"""Upcoming screen: the plan by day, skip / undo / post now / edit / preview, and recent posts."""

from datetime import datetime, timedelta

import pytest
from PySide6.QtWidgets import QLabel

from itposts import db
from itposts.app.base import empty_hint
from itposts.app.context import AppContext
from itposts.app.engine import PAUSED_KEY
from itposts.app.upcoming import UpcomingScreen, day_title, facebook_url
from itposts.db import ItemKind, PostType
from itposts.scheduler import slot_key

NOW = datetime(2027, 1, 4, 8, 0)          # a Monday
MON9, WED9 = datetime(2027, 1, 4, 9, 0), datetime(2027, 1, 6, 9, 0)


class Env:
    def __init__(self, tmp_path, qtbot):
        self.tmp, self.qtbot = tmp_path, qtbot
        self.store = db.open_db(tmp_path / "t.db")
        self.answers: list = []
        self.asked: list[str] = []
        self.told: list[str] = []
        self.previews: list = []
        self.page = self.store.add_page("111", "Ahmad Hussain")
        self.q = self.store.add_queue("Motivation")
        for i in range(3):
            self.store.add_item(ItemKind.QUOTE, text=f"Quote {i + 1}", queue_id=self.q)
        self.slot = self.store.add_slot(["mon", "wed", "fri"], "09:00", PostType.PHOTO, self.q, [self.page],
                                        name="Morning quote")

    def screen(self) -> UpcomingScreen:
        s = UpcomingScreen(self.store, AppContext(db_path=self.tmp / "t.db"))
        self.qtbot.addWidget(s)
        s.now = lambda: NOW
        s.ask = lambda title, text: (self.asked.append(text), self.answers.pop(0))[1]
        s.tell = lambda title, text: self.told.append(text)
        s.slot_dialog = lambda slot=None: self.answers.pop(0)
        s.fixed_dialog = lambda fixed=None: self.answers.pop(0)
        s.show_preview = lambda item, ptype: self.previews.append((item.id, ptype))
        s.show()
        s.refresh()
        return s

    def days(self, s):
        out = []
        for i in range(s.plan.topLevelItemCount()):
            head = s.plan.topLevelItem(i)
            rows = [[head.child(j).text(c) for c in range(6)] for j in range(head.childCount())]
            out.append((head.text(0), rows))
        return out


@pytest.fixture
def env(tmp_path, qtbot):
    e = Env(tmp_path, qtbot)
    yield e
    e.store.close()


def test_day_titles():
    today = NOW.date()
    assert day_title(today, today) == "Today, Mon 04 Jan"
    assert day_title(today + timedelta(days=1), today) == "Tomorrow, Tue 05 Jan"
    assert day_title(today + timedelta(days=2), today) == "Wednesday 06 January"
    assert facebook_url("111_22") == "https://www.facebook.com/111_22"


def test_plan_grouped_by_day(env):
    s = env.screen()
    days = env.days(s)
    assert [d for d, _ in days][:3] == ["Today, Mon 04 Jan", "Wednesday 06 January", "Friday 08 January"]
    assert days[0][1] == [["09:00", "Photo post", "Quote:  Quote 1", "Ahmad Hussain", "Morning quote", ""]]
    assert days[2][1][0][2] == "Quote:  Quote 3"
    assert "Nothing left in its queue" in days[3][1][0][2]          # next Monday: queue empty
    assert "skipped" in days[3][1][0][5]
    assert not s.skip_button.isEnabled() and not s.post_now_button.isEnabled()
    assert s.note.isHidden()


def test_nothing_planned(tmp_path, qtbot):
    store = db.open_db(tmp_path / "e.db")
    try:
        s = UpcomingScreen(store)
        qtbot.addWidget(s)
        assert "Nothing planned" in empty_hint(s.plan) and s.plan.topLevelItemCount() == 0
        assert "Nothing posted yet" in empty_hint(s.recent)
    finally:
        store.close()


def test_skip_and_undo(env):
    s = env.screen()
    s.select(slot_key(env.slot, WED9))
    assert s.skip_button.isEnabled() and s.skip_button.text() == "Skip this one"
    env.answers = [False]
    s.skip_button.click()
    assert env.store.get_job(slot_key(env.slot, WED9)) is None
    env.answers = [True]
    s.skip_button.click()
    assert "The weekly time stays" in env.asked[-1] and s.status.text() == "Skipped."
    wed = env.days(s)[1][1]
    assert wed[0][5] == "Skipped by you"
    assert env.days(s)[2][1][0][2] == "Quote:  Quote 2"                 # Friday gets Wednesday's quote
    assert s.undo_button.isEnabled() and not s.skip_button.isEnabled()  # the skipped row stays selected
    s.undo_button.click()
    assert env.store.get_job(slot_key(env.slot, WED9)) is None
    assert env.days(s)[1][1][0][2] == "Quote:  Quote 2" and env.days(s)[1][1][0][5] == ""


def test_post_now(env):
    s = env.screen()
    checks = []
    s.check_now_requested.connect(lambda: checks.append(1))
    s.select(slot_key(env.slot, WED9))
    env.answers = [True]
    s.post_now_button.click()
    assert "Post this to Ahmad Hussain now?" in env.asked[-1]
    assert "Nothing more is posted at Wed 06 Jan 09:00" in env.asked[-1]
    assert checks == [1] and "Posting it now" in s.status.text()
    job = env.store.get_job(slot_key(env.slot, WED9))
    assert job["status"] == "active" and job["due_at"] == "2027-01-04T08:00"
    days = env.days(s)
    assert days[0][0] == "Today, Mon 04 Jan"
    assert [(r[0], r[2], r[5]) for r in days[0][1]] == [("08:00", "Quote:  Quote 2", "Posting now…"),
                                                        ("09:00", "Quote:  Quote 1", "")]
    assert days[1][0] == "Friday 08 January"                       # Wednesday posts nothing more
    assert days[1][1][0][2] == "Quote:  Quote 3"


def test_post_now_while_paused_says_so(env):
    env.store.set_state(PAUSED_KEY, "1")
    s = env.screen()
    assert "Posting is paused" in s.note.text()
    s.select(slot_key(env.slot, MON9))
    env.answers = [True]
    s.post_now_button.click()
    assert "posting is paused" in s.status.text()


def test_post_now_refused_is_explained(env):
    s = env.screen()
    s.select(slot_key(env.slot, MON9))
    env.store.create_job(slot_key(env.slot, MON9), "slot", env.slot, MON9, PostType.PHOTO, None, [env.page],
                         status="skipped", note="queue empty")      # the scheduler got there first
    env.answers = [True]
    s.post_now_button.click()
    assert "Couldn't post it now: it has already been posted, skipped or started." in env.told[-1]


def test_edit_and_preview(env):
    s = env.screen()
    s.select(slot_key(env.slot, MON9))
    values = {"name": "Morning quote", "weekdays": ["mon"], "time": "10:30", "post_type": PostType.PHOTO,
              "queue_id": env.q, "page_ids": [env.page]}
    env.answers = [values]
    s.edit_button.click()
    assert env.store.get_slot(env.slot).time == "10:30" and "Every time" in s.status.text()
    assert env.days(s)[0][1][0][0] == "10:30"
    s.select(slot_key(env.slot, datetime(2027, 1, 4, 10, 30)))
    s.preview_button.click()
    assert env.previews == [(env.store.list_items(env.q)[0].id, PostType.PHOTO)]


def test_one_off_post_cancel(env):
    item = env.store.add_item(ItemKind.TEXT, text="Closed Friday")
    fid = env.store.add_fixed_post(item, PostType.TEXT, "2027-01-05T18:00", [env.page])
    s = env.screen()
    s.select(f"fixed:{fid}")
    assert s.skip_button.text() == "Cancel this post"
    assert env.days(s)[1][1][0][4] == "one-off post"
    env.answers = [True]
    s.skip_button.click()
    assert "Cancel this one-off post?" in env.asked[-1] and s.status.text() == "Cancelled."
    assert env.store.list_fixed_posts() == []


def test_recent_posts_failures_and_skips(env):
    a, b = env.store.list_items(env.q)[:2]
    env.store.create_job("slot:1@2027-01-01T09:00", "slot", env.slot, datetime(2027, 1, 1, 9),
                         PostType.PHOTO, a.id, [env.page], use_item=True)
    env.store.post_done("slot:1@2027-01-01T09:00", env.page, PostType.PHOTO, a.id, "111_999",
                        datetime(2027, 1, 1, 9))
    env.store.finish_job("slot:1@2027-01-01T09:00", "done")
    env.store.create_job("slot:1@2027-01-02T09:00", "slot", env.slot, datetime(2027, 1, 2, 9),
                         PostType.PHOTO, b.id, [env.page], use_item=True)
    env.store.update_job_page("slot:1@2027-01-02T09:00", env.page, status="failed",
                              error="Facebook said no.")
    env.store.finish_job("slot:1@2027-01-02T09:00", "failed")
    env.store.create_job("slot:1@2027-01-03T09:00", "slot", env.slot, datetime(2027, 1, 3, 9),
                         PostType.PHOTO, None, [env.page], status="skipped", note="missed")
    s = env.screen()
    rows = [[s.recent.topLevelItem(i).text(c) for c in range(5)] for i in range(s.recent.topLevelItemCount())]
    assert rows[0] == ["Sun 03 Jan, 09:00", "Photo post", "", "", "Skipped: the PC was off or asleep"]
    assert rows[1] == ["Sat 02 Jan, 09:00", "Photo post", "Quote:  Quote 2", "Ahmad Hussain",
                       "Failed: Facebook said no."]
    assert rows[2][:4] == ["Fri 01 Jan, 09:00", "Photo post", "Quote:  Quote 1", "Ahmad Hussain"]
    link = s.recent.itemWidget(s.recent.topLevelItem(2), 4)
    assert isinstance(link, QLabel) and "https://www.facebook.com/111_999" in link.text()
    assert link.openExternalLinks()
