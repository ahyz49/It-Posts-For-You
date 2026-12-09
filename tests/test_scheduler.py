"""Scheduler tests with a fake clock and a fake Facebook. 2027-01-04 is a Monday."""

from datetime import UTC, datetime, timedelta

import pytest

from itposts import db
from itposts.db import ItemKind, PostType
from itposts.events import EventKind
from itposts.platform import PostRequest, PublishError, PublishResult
from itposts.prepare import Prepared
from itposts.scheduler import MAX_ATTEMPTS, Scheduler, slot_times
from itposts.vault import Vault

MON = datetime(2027, 1, 4, 8, 0)


class Clock:
    def __init__(self, t: datetime):
        self.t = t

    def __call__(self) -> datetime:
        return self.t

    def advance(self, **kw) -> None:
        self.t += timedelta(**kw)


class FakeFacebook:
    """Publishes into a list. ``fail[fb_page_id]`` = errors to raise first, one per attempt."""

    def __init__(self):
        self.posts: list[tuple[str, PostRequest]] = []
        self.fail: dict[str, list[BaseException]] = {}

    def publish(self, page_id, token, post):
        assert token.startswith("EAA")
        if self.fail.get(page_id):
            raise self.fail[page_id].pop(0)
        self.posts.append((page_id, post))
        return PublishResult(f"{page_id}_{len(self.posts)}")


def fake_prepare(post_type, out_dir, *, file=None, text="", quote="", title="", description="", **_):
    if file is not None and not file.exists():
        from itposts.media import MediaError

        raise MediaError(f"The file is missing: {file}.")
    return Prepared(PostRequest(post_type, file=file, text=text or quote, title=title,
                                description=description))


class World:
    def __init__(self, tmp_path, keyring, start=MON):
        self.store = db.open_db(tmp_path / "t.db")
        self.vault = Vault(keyring)
        self.clock = Clock(start)
        self.fb = FakeFacebook()
        self.tmp = tmp_path
        self.a = self.page("111", "Page A")
        self.b = self.page("222", "Page B")
        self.events = []

    def page(self, fb_id, name, token=True):
        pid = self.store.add_page(fb_id, name)
        if token:
            self.vault.set_page_token(fb_id, f"EAA{fb_id}token0000000000000000000000000000")
        return pid

    def queue(self, name="Motivation", n=5, kind=ItemKind.TEXT):
        q = self.store.add_queue(name)
        for i in range(n):
            self.store.add_item(kind, text=f"{name} {i + 1}", queue_id=q)
        return q

    def _created_now(self, table, row_id):
        self.store.conn.execute(f"UPDATE {table} SET created_at = ? WHERE id = ?",
                                (self.clock.t.astimezone(UTC).isoformat(timespec="seconds"), row_id))

    def slot(self, days, at, queue, pages=None, post_type=PostType.TEXT, name=""):
        sid = self.store.add_slot(days, at, post_type, queue, pages or [self.a], name)
        self._created_now("slots", sid)
        return sid

    def scheduler(self, **kw):
        return Scheduler(self.store, self.vault, self.fb, self.tmp / "work", clock=self.clock,
                         prepare_fn=kw.pop("prepare_fn", fake_prepare), **kw)

    def run(self, sched=None, *, until: datetime, every=timedelta(minutes=30)):
        sched = sched or self.scheduler()
        while self.clock.t <= until:
            self.events += sched.tick()
            self.clock.t += every
        return sched

    def kinds(self):
        return [e.kind for e in self.events]

    def texts(self, page="111"):
        return [p.text for fb, p in self.fb.posts if fb == page]


@pytest.fixture
def w(tmp_path, memory_keyring):
    return World(tmp_path, memory_keyring)


# ------------------------------------------------------------------ slot times

def test_slot_times():
    times = slot_times(["mon", "fri"], "09:00", MON, MON + timedelta(days=7))
    assert times == [datetime(2027, 1, 4, 9), datetime(2027, 1, 8, 9)]
    assert slot_times(["mon"], "08:00", MON, MON + timedelta(hours=1)) == []           # 'after' is exclusive
    assert slot_times(["mon"], "08:00", MON - timedelta(minutes=1), MON) == [MON]      # 'until' inclusive


# ------------------------------------------------------------------ a normal week

def test_a_week_of_cross_posting(w):
    q = w.queue(n=5)
    w.slot(["mon", "wed", "fri"], "09:00", q, pages=[w.a, w.b])
    w.run(until=MON + timedelta(days=7))
    assert w.texts("111") == w.texts("222") == ["Motivation 1", "Motivation 2", "Motivation 3"]
    jobs = w.store.conn.execute("SELECT job_key, status FROM jobs ORDER BY due_at").fetchall()
    assert [tuple(j) for j in jobs] == [
        ("slot:1@2027-01-04T09:00", "done"), ("slot:1@2027-01-06T09:00", "done"),
        ("slot:1@2027-01-08T09:00", "done")]
    assert w.kinds().count(EventKind.POSTED) == 6
    assert EventKind.QUEUE_LOW in w.kinds()        # 2 left after Friday
    assert w.store.remaining(q, PostType.TEXT) == 2


def test_posts_go_out_at_the_slot_time(w):
    w.slot(["mon"], "09:00", w.queue())
    sched = w.scheduler()
    w.run(sched, until=datetime(2027, 1, 4, 8, 59), every=timedelta(minutes=1))
    assert w.fb.posts == []
    w.run(sched, until=datetime(2027, 1, 4, 9, 0), every=timedelta(minutes=1))
    assert len(w.fb.posts) == 1


def test_disabled_slot_and_disabled_page(w):
    q = w.queue()
    off = w.slot(["mon"], "09:00", q)
    w.store.set_slot_enabled(off, False)
    w.slot(["mon"], "10:00", q, pages=[w.a, w.b])
    w.store.set_page_enabled(w.b, False)
    w.run(until=datetime(2027, 1, 4, 12))
    assert [fb for fb, _ in w.fb.posts] == ["111"]
    (row,) = [r for r in w.store.job_pages("slot:2@2027-01-04T10:00") if r["page_id"] == w.b]
    assert row["status"] == "skipped"


def test_all_pages_off_keeps_the_item(w):
    q = w.queue(n=2)
    w.slot(["mon", "tue"], "09:00", q)
    w.store.set_page_enabled(w.a, False)
    sched = w.run(until=datetime(2027, 1, 4, 12))
    assert w.store.get_job("slot:1@2027-01-04T09:00")["status"] == "skipped"
    assert w.store.remaining(q, PostType.TEXT) == 2
    w.store.set_page_enabled(w.a, True)
    w.run(sched, until=datetime(2027, 1, 5, 12))
    assert w.texts() == ["Motivation 1"]


# ------------------------------------------------------------------ never twice

def test_restart_does_not_post_again(w):
    w.slot(["mon"], "09:00", w.queue(), pages=[w.a, w.b])
    w.run(until=datetime(2027, 1, 4, 9, 30))
    assert len(w.fb.posts) == 2
    w.run(w.scheduler(), until=datetime(2027, 1, 4, 18))     # a fresh start, same database
    assert len(w.fb.posts) == 2


class Crash(BaseException):
    pass


def test_crash_halfway_resumes_with_the_same_item(w):
    w.slot(["mon"], "09:00", w.queue(), pages=[w.a, w.b])
    w.fb.fail["222"] = [Crash()]
    with pytest.raises(Crash):
        w.run(until=datetime(2027, 1, 4, 9, 0))
    assert w.texts("111") == ["Motivation 1"] and w.texts("222") == []
    w.run(w.scheduler(), until=datetime(2027, 1, 4, 10))     # restarted
    assert w.texts("111") == ["Motivation 1"] and w.texts("222") == ["Motivation 1"]


def test_history_already_posted_is_respected(w):
    w.slot(["mon"], "09:00", w.queue())
    w.store.record("slot:1@2027-01-04T09:00", w.a, PostType.TEXT, "posted", fb_post_id="x")
    w.run(until=datetime(2027, 1, 4, 10))
    assert w.fb.posts == []
    assert w.store.get_job("slot:1@2027-01-04T09:00")["status"] == "done"


def test_clock_going_back_does_not_repeat(w):
    w.slot(["mon"], "09:00", w.queue())
    sched = w.run(until=datetime(2027, 1, 4, 9, 30))
    w.clock.t = datetime(2027, 1, 4, 8, 30)     # e.g. the user fixed the PC clock
    w.run(sched, until=datetime(2027, 1, 4, 10))
    assert len(w.fb.posts) == 1


# ------------------------------------------------------------------ downtime

def test_first_start_does_not_post_old_times(w):
    w.clock.t = datetime(2027, 1, 3)
    w.slot(["mon"], "09:00", w.queue())
    w.clock.t = datetime(2027, 1, 4, 10)     # app started for the first time after 09:00
    w.run(until=datetime(2027, 1, 4, 12))
    assert w.fb.posts == []


def test_slot_added_after_its_time_starts_next_week(w):
    w.clock.t = datetime(2027, 1, 4, 10)
    sched = w.scheduler()
    sched.tick()
    w.slot(["mon"], "09:00", w.queue())
    w.run(sched, until=datetime(2027, 1, 11, 8))
    assert w.fb.posts == []
    w.run(sched, until=datetime(2027, 1, 11, 9))
    assert len(w.fb.posts) == 1


def test_sleep_gap_posts_only_the_latest_time_once(w):
    q = w.queue(n=5)
    w.slot(["mon", "tue", "wed", "thu"], "09:00", q)
    sched = w.scheduler()
    sched.tick()                                     # Mon 08:00
    w.clock.t = datetime(2027, 1, 7, 10, 0)          # PC asleep until Thursday 10:00
    w.run(sched, until=datetime(2027, 1, 7, 12))
    assert w.texts() == ["Motivation 1"]
    assert w.store.get_job("slot:1@2027-01-07T09:00")["status"] == "done"
    missed = [e.message for e in w.events if e.kind == EventKind.MISSED]
    assert missed == ["3 earlier time(s) of 'text at 09:00' passed while the PC was off or asleep; "
                      "only the latest is posted."]
    assert w.store.remaining(q, PostType.TEXT) == 4


def test_too_late_is_missed_not_posted(w):
    q = w.queue()
    w.slot(["mon"], "09:00", q, name="Morning quote")
    sched = w.scheduler()
    sched.tick()
    w.clock.t = datetime(2027, 1, 4, 22, 0)          # 13 hours late (catch-up is 12)
    w.run(sched, until=datetime(2027, 1, 4, 23))
    assert w.fb.posts == []
    assert w.store.get_job("slot:1@2027-01-04T09:00")["status"] == "skipped"
    assert any("Missed 'Morning quote' of Mon 04 Jan 09:00" in e.message for e in w.events)
    assert w.store.remaining(q, PostType.TEXT) == 5          # the item stays for next time


# ------------------------------------------------------------------ empty queue

def test_empty_queue_skips_and_asks_for_content(w):
    q = w.queue(n=1)
    w.slot(["mon", "tue", "wed"], "09:00", q, name="Daily")
    sched = w.run(until=datetime(2027, 1, 5, 12))
    assert w.texts() == ["Motivation 1"]
    assert w.store.get_job("slot:1@2027-01-05T09:00")["status"] == "skipped"
    empty = [e.message for e in w.events if e.kind == EventKind.QUEUE_EMPTY]
    assert empty == ["Skipped 'Daily' of Tue 05 Jan 09:00: the queue 'Motivation' has no text content left. "
                     "Please add more."]
    assert any("now out of text content" in e.message for e in w.events if e.kind == EventKind.QUEUE_LOW)
    w.store.add_item(ItemKind.TEXT, text="Fresh", queue_id=q)
    w.run(sched, until=datetime(2027, 1, 6, 12))
    assert w.texts() == ["Motivation 1", "Fresh"]


def test_queue_only_gives_compatible_content(w):
    q = w.store.add_queue("Mixed")
    w.store.add_item(ItemKind.TEXT, text="words", queue_id=q)
    w.store.add_item(ItemKind.QUOTE, text="a quote", queue_id=q)
    w.slot(["mon"], "09:00", q, post_type=PostType.PHOTO)
    w.run(until=datetime(2027, 1, 4, 10))
    (_, post), = w.fb.posts
    assert post.post_type == PostType.PHOTO and post.text == "a quote"


# ------------------------------------------------------------------ one-off posts

def test_fixed_post_runs_once_on_time(w):
    item = w.store.add_item(ItemKind.TEXT, text="Happy new week")
    fid = w.store.add_fixed_post(item, PostType.TEXT, "2027-01-04T15:30", [w.a, w.b])
    w.run(until=datetime(2027, 1, 4, 15, 29), every=timedelta(minutes=1))
    assert w.fb.posts == []
    w.run(until=datetime(2027, 1, 5), every=timedelta(minutes=1))
    assert w.texts("111") == w.texts("222") == ["Happy new week"]
    assert w.store.list_fixed_posts(None)[0].status == "done" and fid == 1


def test_fixed_post_long_missed(w):
    item = w.store.add_item(ItemKind.TEXT, text="old")
    w.store.add_fixed_post(item, PostType.TEXT, "2027-01-03T09:00", [w.a])
    w.run(until=MON)
    assert w.fb.posts == []
    assert w.store.list_fixed_posts(None)[0].status == "failed"
    assert w.kinds() == [EventKind.MISSED]


def test_fixed_post_shortly_missed_is_caught_up(w):
    item = w.store.add_item(ItemKind.TEXT, text="late but fine")
    w.store.add_fixed_post(item, PostType.TEXT, "2027-01-04T06:00", [w.a])
    w.run(until=MON)
    assert w.texts() == ["late but fine"]


# ------------------------------------------------------------------ problems

def test_temporary_problem_is_retried(w):
    w.slot(["mon"], "09:00", w.queue())
    w.fb.fail["111"] = [PublishError("network down", retry=True), PublishError("network down", retry=True)]
    w.run(until=datetime(2027, 1, 4, 10), every=timedelta(minutes=1))
    assert w.texts() == ["Motivation 1"]
    assert w.kinds().count(EventKind.RETRYING) == 2
    posted = [e for e in w.events if e.kind == EventKind.POSTED][0]
    assert posted.at == datetime(2027, 1, 4, 9, 20)           # 09:00 → +5 min → +15 min
    failed = w.store.conn.execute("SELECT COUNT(*) FROM history WHERE status = 'failed'").fetchone()[0]
    assert failed == 2


def test_gives_up_after_the_last_retry(w):
    w.slot(["mon"], "09:00", w.queue())
    w.fb.fail["111"] = [PublishError("Facebook is down", retry=True) for _ in range(10)]
    w.run(until=datetime(2027, 1, 5), every=timedelta(minutes=5))
    assert w.fb.posts == []
    assert w.kinds().count(EventKind.RETRYING) == MAX_ATTEMPTS - 1
    assert w.kinds()[-1] == EventKind.FAILED
    assert w.store.get_job("slot:1@2027-01-04T09:00")["status"] == "failed"


def test_broken_connection_asks_to_reconnect_and_other_pages_still_post(w):
    w.slot(["mon"], "09:00", w.queue(), pages=[w.a, w.b])
    w.fb.fail["111"] = [PublishError("Reconnect this Page.", reconnect=True)]
    w.run(until=datetime(2027, 1, 4, 12))
    assert w.texts("222") == ["Motivation 1"] and w.texts("111") == []
    assert EventKind.RECONNECT in w.kinds() and EventKind.RETRYING not in w.kinds()
    assert w.store.get_job("slot:1@2027-01-04T09:00")["status"] == "done"


def test_missing_token_asks_to_reconnect(w):
    c = w.page("333", "Page C", token=False)
    w.slot(["mon"], "09:00", w.queue(), pages=[c])
    w.run(until=datetime(2027, 1, 4, 10))
    (e,) = [e for e in w.events if e.kind == EventKind.RECONNECT]
    assert "Page C isn't connected any more" in e.message


def test_unexpected_publisher_bug_is_retried(w):
    w.slot(["mon"], "09:00", w.queue())
    w.fb.fail["111"] = [RuntimeError("boom")]
    w.run(until=datetime(2027, 1, 4, 10))
    assert w.texts() == ["Motivation 1"]


def test_missing_file_fails_the_post(w):
    q = w.store.add_queue("Photos")
    w.store.add_item(ItemKind.IMAGE, file_path=str(w.tmp / "deleted.jpg"), queue_id=q)
    w.slot(["mon"], "09:00", q, post_type=PostType.PHOTO)
    w.run(until=datetime(2027, 1, 4, 10))
    assert w.fb.posts == []
    (e,) = [e for e in w.events if e.kind == EventKind.FAILED]
    assert "The file is missing" in e.message
    assert w.store.get_job("slot:1@2027-01-04T09:00")["status"] == "failed"


# ------------------------------------------------------------------ Reel limit

def test_thirty_reels_per_page_per_day(w, monkeypatch):
    import itposts.scheduler as sch

    monkeypatch.setattr(sch, "REELS_PER_24H", 3)          # same logic, smaller numbers
    clip = w.tmp / "clip.mp4"
    clip.write_bytes(b"x")
    for minute in range(4):
        item = w.store.add_item(ItemKind.VIDEO, file_path=str(clip))
        w.store.add_fixed_post(item, PostType.REEL, f"2027-01-04T09:0{minute}", [w.a])
    w.run(until=datetime(2027, 1, 4, 12), every=timedelta(minutes=1))
    assert len(w.fb.posts) == 3
    (e,) = [e for e in w.events if e.kind == EventKind.LIMIT]
    assert "waits until Tue 05 Jan 09:01" in e.message
    w.run(until=datetime(2027, 1, 5, 9, 0), every=timedelta(minutes=30))
    assert len(w.fb.posts) == 3
    w.run(until=datetime(2027, 1, 5, 9, 2), every=timedelta(minutes=1))
    assert len(w.fb.posts) == 4


# ------------------------------------------------------------------ with the real preparation

def test_real_quote_card_is_prepared_and_cleaned_up(w):
    from itposts.prepare import prepare

    q = w.queue("Quotes", n=1, kind=ItemKind.QUOTE)
    w.slot(["mon"], "09:00", q, post_type=PostType.PHOTO)
    w.run(w.scheduler(prepare_fn=prepare), until=datetime(2027, 1, 4, 9, 30))
    (_, post), = w.fb.posts
    assert post.file.name.startswith("quote-") and post.post_type == PostType.PHOTO
    assert not post.file.exists()                    # the work folder is removed once posted
