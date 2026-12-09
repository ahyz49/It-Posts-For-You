"""Skip one time, undo it, and post one time now: only that occurrence changes, never twice."""

from datetime import datetime, timedelta

import pytest
from test_scheduler import MON, World

from itposts.db import ItemKind, PostType
from itposts.planner import plan_ahead
from itposts.scheduler import SKIPPED_BY_YOU, post_now, skip_occurrence, slot_key, undo_skip

MON9 = datetime(2027, 1, 4, 9, 0)
WED9 = datetime(2027, 1, 6, 9, 0)
FRI9 = datetime(2027, 1, 8, 9, 0)


@pytest.fixture
def w(tmp_path, memory_keyring):
    return World(tmp_path, memory_keyring)


def week(w):
    q = w.queue(n=5)
    sid = w.slot(["mon", "wed", "fri"], "09:00", q, pages=[w.a, w.b])
    return q, sid


def test_plan_entries_know_their_occurrence(w):
    q, sid = week(w)
    plans = plan_ahead(w.store, MON, MON + timedelta(days=7))
    assert [(p.source, p.source_id, p.key) for p in plans] == [
        ("slot", sid, slot_key(sid, t)) for t in (MON9, WED9, FRI9)]


def test_skip_one_time_keeps_the_item_for_the_next(w):
    q, sid = week(w)
    skip_occurrence(w.store, "slot", sid, WED9)
    plans = plan_ahead(w.store, MON, MON + timedelta(days=7))
    assert [(p.at, p.item.text) for p in plans] == [(MON9, "Motivation 1"), (FRI9, "Motivation 2")]
    w.run(until=MON + timedelta(days=7))
    assert w.texts("111") == w.texts("222") == ["Motivation 1", "Motivation 2"]   # Wednesday: nothing
    job = w.store.get_job(slot_key(sid, WED9))
    assert (job["status"], job["note"]) == ("skipped", SKIPPED_BY_YOU)
    with pytest.raises(ValueError, match="already"):
        skip_occurrence(w.store, "slot", sid, WED9)


def test_undo_skip_before_its_time(w):
    q, sid = week(w)
    skip_occurrence(w.store, "slot", sid, WED9)
    assert [j["job_key"] for j in w.store.skipped_jobs(SKIPPED_BY_YOU, MON)] == [slot_key(sid, WED9)]
    undo_skip(w.store, slot_key(sid, WED9), MON)
    assert w.store.skipped_jobs(SKIPPED_BY_YOU, MON) == []
    w.run(until=MON + timedelta(days=7))
    assert w.texts("111") == ["Motivation 1", "Motivation 2", "Motivation 3"]
    with pytest.raises(ValueError, match="isn't skipped"):
        undo_skip(w.store, slot_key(sid, WED9), MON)


def test_undo_skip_after_its_time_is_refused(w):
    q, sid = week(w)
    skip_occurrence(w.store, "slot", sid, MON9)
    with pytest.raises(ValueError, match="time has passed"):
        undo_skip(w.store, slot_key(sid, MON9), MON9 + timedelta(minutes=1))


def test_post_a_later_time_now_posts_the_content_shown_once(w):
    q, sid = week(w)
    plans = plan_ahead(w.store, MON, MON + timedelta(days=7))
    wed = plans[1]
    assert wed.item.text == "Motivation 2"
    post_now(w.store, "slot", sid, wed.at, wed.item.id, MON)
    w.run(until=MON)                                   # one check, Monday 08:00
    assert w.texts("111") == w.texts("222") == ["Motivation 2"]
    # the rest of the week: Monday and Friday post the next items, Wednesday posts nothing more
    w.run(until=MON + timedelta(days=7))
    assert w.texts("111") == w.texts("222") == ["Motivation 2", "Motivation 1", "Motivation 3"]
    assert len(w.store.conn.execute("SELECT * FROM history WHERE status = 'posted'").fetchall()) == 6
    with pytest.raises(ValueError, match="already"):
        post_now(w.store, "slot", sid, wed.at, plans[2].item.id, MON)


def test_post_now_twice_or_with_used_content_is_refused(w):
    q, sid = week(w)
    plans = plan_ahead(w.store, MON, MON + timedelta(days=7))
    post_now(w.store, "slot", sid, plans[0].at, plans[0].item.id, MON)
    with pytest.raises(ValueError, match="already been posted, skipped or started"):
        post_now(w.store, "slot", sid, plans[0].at, plans[0].item.id, MON)
    with pytest.raises(ValueError, match="already posted or deleted"):         # same item, other time
        post_now(w.store, "slot", sid, plans[1].at, plans[0].item.id, MON)
    w.run(until=MON + timedelta(days=7))
    assert w.texts("111") == ["Motivation 1", "Motivation 2", "Motivation 3"]


def test_post_now_needs_content_and_a_page(w):
    q, sid = week(w)
    with pytest.raises(ValueError, match="nothing to post"):
        post_now(w.store, "slot", sid, MON9, None, MON)
    w.store.set_page_enabled(w.a, False)
    w.store.set_page_enabled(w.b, False)
    item = w.store.next_item(q, PostType.TEXT)
    with pytest.raises(ValueError, match="switched off"):
        post_now(w.store, "slot", sid, MON9, item.id, MON)
    w.store.set_page_enabled(w.a, True)
    post_now(w.store, "slot", sid, MON9, item.id, MON)
    w.run(until=MON)
    assert w.texts("111") == ["Motivation 1"] and w.texts("222") == []
    photo = w.store.add_item(ItemKind.IMAGE, file_path=str(w.tmp / "x.jpg"), queue_id=q)
    with pytest.raises(ValueError, match="deleted or changed"):       # a photo can't be a text post
        post_now(w.store, "slot", sid, WED9, photo, MON)


def test_one_off_post_now_and_cancel(w):
    a = w.store.add_item(ItemKind.TEXT, text="Sale today")
    b = w.store.add_item(ItemKind.TEXT, text="Closed Friday")
    fa = w.store.add_fixed_post(a, PostType.TEXT, "2027-01-06T18:00", [w.a])
    fb = w.store.add_fixed_post(b, PostType.TEXT, "2027-01-08T18:00", [w.a])
    post_now(w.store, "fixed", fa, datetime(2027, 1, 6, 18), None, MON)
    with pytest.raises(ValueError, match="already"):
        post_now(w.store, "fixed", fa, datetime(2027, 1, 6, 18), None, MON)
    assert skip_occurrence(w.store, "fixed", fb, datetime(2027, 1, 8, 18)) is None
    w.run(until=MON + timedelta(days=7))
    assert w.texts("111") == ["Sale today"]
    assert w.store.get_fixed_post(fa).status == "done"
    assert w.store.get_item(b) is None and w.store.get_fixed_post(fb) is None   # made only for that post


def test_recent_jobs(w):
    q, sid = week(w)
    skip_occurrence(w.store, "slot", sid, WED9)
    w.run(until=MON + timedelta(days=3))
    recent = w.store.recent_jobs(MON + timedelta(days=3))
    assert [(r["due_at"], r["status"]) for r in recent] == [
        ("2027-01-06T09:00", "skipped"), ("2027-01-04T09:00", "done")]
    assert w.store.recent_jobs(MON) == []                 # nothing due by then


def test_a_time_that_isnt_the_slots_is_refused(w):
    q, sid = week(w)
    with pytest.raises(ValueError, match="changed meanwhile"):
        skip_occurrence(w.store, "slot", sid, datetime(2027, 1, 5, 9, 0))      # a Tuesday
    w.store.update_slot(sid, ["mon", "wed", "fri"], "10:00", PostType.TEXT, q, [w.a])
    item = w.store.next_item(q, PostType.TEXT)
    with pytest.raises(ValueError, match="changed meanwhile"):
        post_now(w.store, "slot", sid, WED9, item.id, MON)                     # shown as 09:00, now 10:00
    with pytest.raises(ValueError, match="no longer exists"):
        skip_occurrence(w.store, "slot", 999, WED9)
