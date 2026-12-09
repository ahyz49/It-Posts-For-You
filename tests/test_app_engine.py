"""Background posting: the real scheduler in the app's worker thread, with a fake clock and a
fake Facebook (see test_scheduler). 2027-01-04 is a Monday."""

from datetime import datetime

import pytest
from test_scheduler import World, fake_prepare

from itposts.app.engine import BLOCKED, ON, PAUSED, PAUSED_KEY, PostingEngine
from itposts.events import EventKind
from itposts.runlock import RunLock
from itposts.scheduler import Scheduler

MON_0859 = datetime(2027, 1, 4, 8, 59)


@pytest.fixture
def w(tmp_path, memory_keyring):
    return World(tmp_path, memory_keyring, start=MON_0859)


class Run:
    """An engine plus everything it reported."""

    def __init__(self, w, qtbot):
        self.w, self.qtbot = w, qtbot
        self.lock_path = w.tmp / "run.lock"
        self.engine = PostingEngine(
            w.tmp / "t.db",
            lambda store: Scheduler(store, w.vault, w.fb, w.tmp / "work", clock=w.clock,
                                    prepare_fn=fake_prepare),
            self.lock_path, interval_ms=40, clock=w.clock)
        self.events, self.notified, self.states = [], [], []
        self.engine.event.connect(self.events.append)
        self.engine.notify.connect(self.notified.append)
        self.engine.status_changed.connect(lambda s, _m: self.states.append(s))

    def start(self, expect=ON):
        self.engine.start()
        self.wait_state(expect)

    def wait_state(self, state):
        self.qtbot.waitUntil(lambda: self.engine.state == state, timeout=5000)

    def stop(self):
        with self.qtbot.waitSignal(self.engine.finished, timeout=5000):
            self.engine.shutdown()
        assert self.engine.wait(5000)

    def kinds(self):
        return [e.kind for e in self.events]


@pytest.fixture
def run(w, qtbot):
    r = Run(w, qtbot)
    yield r
    if r.engine.running:
        r.stop()


def test_a_due_post_is_published_from_the_background_thread(w, run, qtbot):
    w.slot(["mon"], "09:00", w.queue(n=3))
    run.start()                                   # 08:59: first look, nothing due
    assert w.fb.posts == []
    w.clock.t = datetime(2027, 1, 4, 9, 0)
    qtbot.waitUntil(lambda: len(w.fb.posts) == 1, timeout=5000)
    qtbot.waitUntil(lambda: EventKind.POSTED in run.kinds(), timeout=5000)
    assert w.texts() == ["Motivation 1"]
    qtbot.wait(200)                               # many more ticks: never posted twice
    assert len(w.fb.posts) == 1
    # the event reached the database through the thread's own connection
    assert any(r["kind"] == "posted" for r in w.store.list_events(10))


def test_pause_stops_posting_and_resume_skips_the_paused_times(w, run, qtbot):
    w.slot(["mon", "tue"], "09:00", w.queue(n=3))
    run.start()
    run.engine.pause()
    run.wait_state(PAUSED)
    assert w.store.get_state(PAUSED_KEY) == "1"
    w.clock.t = datetime(2027, 1, 4, 9, 30)       # Monday's time passes while paused
    qtbot.wait(250)
    assert w.fb.posts == []

    run.engine.resume()
    run.wait_state(ON)
    assert w.store.get_state(PAUSED_KEY) == "0"
    qtbot.wait(250)
    assert w.fb.posts == []                       # not posted late...
    assert EventKind.MISSED not in run.kinds()    # ...and not reported as missed

    w.clock.t = datetime(2027, 1, 5, 9, 0)        # Tuesday's time: posted normally
    qtbot.waitUntil(lambda: len(w.fb.posts) == 1, timeout=5000)


def test_a_paused_app_stays_paused_after_a_restart(w, run, qtbot):
    w.store.set_state(PAUSED_KEY, "1")
    w.slot(["mon"], "09:00", w.queue())
    w.clock.t = datetime(2027, 1, 4, 9, 0)
    run.start(expect=PAUSED)
    qtbot.wait(200)
    assert w.fb.posts == []


def test_waits_while_another_copy_holds_the_lock(w, run, qtbot):
    w.slot(["mon"], "09:00", w.queue())
    w.store.set_state("last_tick", "2027-01-04T08:59:00")   # the other copy has been posting
    other = RunLock(run.lock_path).__enter__()    # e.g. "itposts run" in PowerShell
    try:
        run.start(expect=BLOCKED)
        w.clock.t = datetime(2027, 1, 4, 9, 0)
        qtbot.wait(200)
        assert w.fb.posts == []
    finally:
        other.__exit__(None, None, None)
    run.wait_state(ON)                            # takes over by itself
    qtbot.waitUntil(lambda: len(w.fb.posts) == 1, timeout=5000)


def test_quit_releases_the_lock(w, run):
    run.start()
    with pytest.raises(Exception):  # noqa: B017,PT011 - held by the engine
        RunLock(run.lock_path).__enter__()
    run.stop()
    assert not run.engine.running
    RunLock(run.lock_path).__enter__().__exit__(None, None, None)   # free again


def test_attention_events_are_sent_for_a_pop_up(w, run, qtbot):
    w.slot(["mon"], "09:00", w.queue(n=0))        # nothing to post
    run.start()
    w.clock.t = datetime(2027, 1, 4, 9, 0)
    qtbot.waitUntil(lambda: any(e.kind == EventKind.QUEUE_EMPTY for e in run.notified), timeout=5000)
    qtbot.wait(200)                               # repeats about the same queue stay quiet
    assert sum(e.kind == EventKind.QUEUE_EMPTY for e in run.notified) == 1


def test_shutdown_before_start_still_finishes(w, qtbot):
    r = Run(w, qtbot)
    with qtbot.waitSignal(r.engine.finished, timeout=2000):
        r.engine.shutdown()


def test_check_now_posts_without_waiting_for_the_next_tick(w, qtbot, tmp_path):
    from itposts.app.engine import PostingEngine as Engine
    from itposts.planner import plan_ahead
    from itposts.scheduler import post_now

    q = w.queue(n=3)
    sid = w.slot(["wed"], "09:00", q)
    def make(store):
        return Scheduler(store, w.vault, w.fb, w.tmp / "work", clock=w.clock, prepare_fn=fake_prepare)

    engine = Engine(w.tmp / "t.db", make, tmp_path / "run.lock", interval_ms=60_000,
                    clock=w.clock)                       # without check_now: next tick in a minute
    engine.start()
    qtbot.waitUntil(lambda: engine.state == ON, timeout=5000)
    [wed] = plan_ahead(w.store, w.clock.t, w.clock.t.replace(day=7))
    post_now(w.store, "slot", sid, wed.at, wed.item.id, w.clock.t)
    engine.check_now()
    qtbot.waitUntil(lambda: len(w.fb.posts) == 1, timeout=5000)
    assert w.texts() == ["Motivation 1"]
    with qtbot.waitSignal(engine.finished, timeout=5000):
        engine.shutdown()
    assert engine.wait(5000)
