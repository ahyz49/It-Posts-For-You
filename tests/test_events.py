from datetime import datetime, timedelta

import pytest

from itposts import db, paths
from itposts.events import Event, EventKind, EventStream
from itposts.log import register_secret, setup_logging

T = datetime(2027, 1, 4, 9, 0)


@pytest.fixture
def store(tmp_path):
    return db.open_db(tmp_path / "e.db")


def ev(kind, at=T, topic=None, msg="something"):
    return Event(kind, msg, at, topic=topic)


def test_events_are_saved_logged_and_sent_to_listeners(store):
    setup_logging(paths.log_dir())
    seen = []
    stream = EventStream(store)
    stream.subscribe(seen.append)
    stream.emit([ev(EventKind.POSTED, msg="Posted the photo to Page A."),
                 ev(EventKind.FAILED, msg="Gave up posting the reel to Page B: too big")])
    assert [e.kind for e in seen] == [EventKind.POSTED, EventKind.FAILED]
    rows = store.list_events()
    assert [r["kind"] for r in rows] == ["failed", "posted"]           # newest first (same time: by id)
    text = (paths.log_dir() / "itposts.log").read_text(encoding="utf-8")
    assert "posted: Posted the photo to Page A." in text
    assert "WARNING" in text and "failed: Gave up posting the reel to Page B: too big" in text


def test_only_things_that_need_the_user_are_notified(store):
    shown = []
    stream = EventStream(store, notify=shown.append)
    stream.emit([ev(k) for k in EventKind])
    assert {e.kind for e in shown} == {EventKind.FAILED, EventKind.QUEUE_EMPTY, EventKind.QUEUE_LOW,
                                       EventKind.MISSED, EventKind.RECONNECT, EventKind.LIMIT}
    assert [bool(r["notified"]) for r in store.list_events(kinds=["posted", "retrying"])] == [False, False]


def test_posted_can_be_notified_when_wanted(store):
    shown = []
    EventStream(store, notify=shown.append, notify_posted=True).emit([ev(EventKind.POSTED)])
    assert len(shown) == 1


def test_repeats_about_the_same_thing_are_notified_twice_a_day_at_most(store):
    shown = []
    stream = EventStream(store, notify=shown.append)
    q1, q2 = "queue:1:photo", "queue:2:photo"
    stream.emit([ev(EventKind.QUEUE_LOW, T, q1), ev(EventKind.QUEUE_LOW, T, q1)])
    stream.emit([ev(EventKind.QUEUE_LOW, T + timedelta(hours=2), q1),
                 ev(EventKind.QUEUE_LOW, T + timedelta(hours=2), q2),
                 ev(EventKind.QUEUE_EMPTY, T + timedelta(hours=2), q1)])     # another kind: its own clock
    stream.emit([ev(EventKind.QUEUE_LOW, T + timedelta(hours=12), q1)])
    assert [(e.kind, e.topic, e.at.hour) for e in shown] == [
        (EventKind.QUEUE_LOW, q1, 9), (EventKind.QUEUE_LOW, q2, 11), (EventKind.QUEUE_EMPTY, q1, 11),
        (EventKind.QUEUE_LOW, q1, 21)]
    assert len(store.list_events()) == 6     # all saved, even when not notified


def test_events_without_a_topic_are_always_notified(store):
    shown = []
    EventStream(store, notify=shown.append).emit([ev(EventKind.FAILED), ev(EventKind.FAILED)])
    assert len(shown) == 2


def test_a_broken_listener_or_notifier_does_not_stop_anything(store):
    def boom(_):
        raise RuntimeError("tray icon gone")

    stream = EventStream(store, notify=boom)
    stream.subscribe(boom)
    got = []
    stream.subscribe(got.append)
    stream.emit([ev(EventKind.FAILED), ev(EventKind.POSTED)])
    assert len(got) == 2 and len(store.list_events()) == 2


def test_secrets_never_reach_the_event_log(store):
    secret = "EAAJsecretPageToken1234567890abcdefghijklmnopq"
    register_secret(secret)
    EventStream(store).emit([ev(EventKind.FAILED, msg=f"oops {secret} access_token=abc123def456")])
    (row,) = store.list_events()
    assert secret not in row["message"] and "abc123def456" not in row["message"]


def test_old_events_are_pruned(store):
    stream = EventStream(store)
    stream.emit([ev(EventKind.POSTED, T - timedelta(days=91)), ev(EventKind.POSTED, T - timedelta(days=89))])
    assert stream.prune(T) == 1
    assert len(store.list_events()) == 1


def test_seen_and_filters(store):
    EventStream(store).emit([ev(EventKind.POSTED), ev(EventKind.RECONNECT)])
    assert len(store.list_events(unseen_only=True)) == 2
    assert [r["kind"] for r in store.list_events(kinds=["reconnect"])] == ["reconnect"]
    store.mark_events_seen()
    assert store.list_events(unseen_only=True) == []


def test_scheduler_events_flow_through_the_stream(tmp_path, memory_keyring):
    from test_scheduler import World

    w = World(tmp_path, memory_keyring)
    q = w.queue(n=1)
    w.slot(["mon", "tue", "wed"], "09:00", q, name="Daily")
    shown = []
    stream = EventStream(w.store, notify=shown.append)
    sched = w.scheduler()
    t = w.clock.t
    while w.clock.t <= t + timedelta(days=3):
        stream.emit(sched.tick())
        w.clock.advance(minutes=30)
    kinds = [r["kind"] for r in reversed(w.store.list_events(200))]
    assert kinds == ["queue_low", "posted", "queue_empty", "queue_empty"]
    # queue low once, then the empty queue on Tuesday and Wednesday (24 h apart: both notified)
    assert [e.kind for e in shown] == [EventKind.QUEUE_LOW, EventKind.QUEUE_EMPTY, EventKind.QUEUE_EMPTY]
