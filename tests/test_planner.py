"""dry-run must show exactly what the scheduler will do. 2027-01-04 is a Monday."""

from datetime import datetime, timedelta
from pathlib import Path

import pytest
from test_scheduler import MON, World

from itposts.db import ItemKind, PostType
from itposts.planner import plan_ahead


@pytest.fixture
def sample(tmp_path, memory_keyring):
    w = World(tmp_path, memory_keyring)
    s = w.store
    motivation = s.add_queue("Motivation")
    for q in ("Quote one", "Quote two", "Quote three"):
        s.add_item(ItemKind.QUOTE, text=q, queue_id=motivation)
    s.add_item(ItemKind.TEXT, text="A text post", queue_id=motivation)   # photos can't use this
    clips = s.add_queue("Clips")
    for name in ("clip1.mp4", "clip2.mp4"):
        f = tmp_path / name
        f.write_bytes(b"x")
        s.add_item(ItemKind.VIDEO, file_path=str(f), queue_id=clips)
    w.slot(["mon", "wed", "fri"], "09:00", motivation, pages=[w.a, w.b], post_type=PostType.PHOTO,
           name="Morning quote")
    w.slot(["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "18:00", clips, post_type=PostType.REEL)
    one_off = s.add_item(ItemKind.TEXT, text="Tuesday news")
    s.add_fixed_post(one_off, PostType.TEXT, "2027-01-05T12:00", [w.a])
    return w


def summary(plans):
    return [(f"{p.at:%a %H:%M}", str(p.post_type), ",".join(p.pages),
             (p.item.text or Path(p.item.file_path).name) if p.item else "-", bool(p.notes))
            for p in plans]


def test_week_matches_the_schedule_worked_out_by_hand(sample):
    plans = plan_ahead(sample.store, MON, MON + timedelta(days=7))
    assert summary(plans) == [
        ("Mon 09:00", "photo", "Page A,Page B", "Quote one", False),
        ("Mon 18:00", "reel", "Page A", "clip1.mp4", False),
        ("Tue 12:00", "text", "Page A", "Tuesday news", False),
        ("Tue 18:00", "reel", "Page A", "clip2.mp4", False),
        ("Wed 09:00", "photo", "Page A,Page B", "Quote two", False),
        ("Wed 18:00", "reel", "Page A", "-", True),
        ("Thu 18:00", "reel", "Page A", "-", True),
        ("Fri 09:00", "photo", "Page A,Page B", "Quote three", False),
        ("Fri 18:00", "reel", "Page A", "-", True),
        ("Sat 18:00", "reel", "Page A", "-", True),
        ("Sun 18:00", "reel", "Page A", "-", True),
    ]
    assert plans[5].notes == ["skipped: the queue 'Clips' has no reel content left by then"]
    assert plans[0].content == 'quote: "Quote one"' and plans[1].content == "video: clip1.mp4"


def test_dry_run_changes_nothing(sample):
    before = sample.store.remaining(1, PostType.PHOTO)
    plan_ahead(sample.store, MON, MON + timedelta(days=7))
    assert sample.store.remaining(1, PostType.PHOTO) == before
    assert sample.store.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0


def test_the_scheduler_then_posts_exactly_that(sample):
    plans = plan_ahead(sample.store, MON, MON + timedelta(days=7))
    expected = [(p.at, p.item.id, name) for p in plans if p.item for name in p.pages]
    sample.run(until=MON + timedelta(days=7), every=timedelta(minutes=15))
    posted = sample.store.conn.execute(
        "SELECT j.due_at, h.item_id, p.name FROM history h JOIN jobs j ON j.job_key = h.job_key"
        " JOIN pages p ON p.id = h.page_id WHERE h.status = 'posted' ORDER BY j.due_at, p.name").fetchall()
    assert [(datetime.fromisoformat(r[0]), r[1], r[2]) for r in posted] == expected


def test_already_done_times_are_not_planned_again(sample):
    sample.run(until=datetime(2027, 1, 4, 10))
    plans = plan_ahead(sample.store, datetime(2027, 1, 4, 8), datetime(2027, 1, 4, 20))
    assert [f"{p.at:%H:%M}" for p in plans] == ["18:00"]


def test_switched_off_pages_and_reel_limit(sample, monkeypatch):
    import itposts.planner as planner

    monkeypatch.setattr(planner, "REELS_PER_24H", 1)
    sample.store.set_page_enabled(sample.b, False)
    sample.slot(["mon"], "20:00", 2, post_type=PostType.REEL)        # a second Reel 2 hours later
    plans = plan_ahead(sample.store, MON, MON + timedelta(days=1))
    assert plans[0].pages == ["Page A"]
    assert [(f"{p.at:%H:%M}", p.notes) for p in plans[1:]] == [
        ("18:00", []), ("20:00", ["Page A: over Facebook's 1 Reels a day, so it waits"])]
