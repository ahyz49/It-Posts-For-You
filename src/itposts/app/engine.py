"""Posting in the background: the Phase 1 scheduler, run by a worker thread inside the app.

``PostingEngine`` lives in the window's thread and owns a ``QThread``. Its ``PostingWorker`` lives
in that thread, opens its own database connection (WAL lets the window read meanwhile), holds the
run lock, and ticks the scheduler every 30 seconds. What happens comes back to the window as Qt
signals, which Qt delivers in the window's thread:

  status_changed(state, message)   state: starting / on / paused / blocked / error
  event(Event)                     every event, for the screens
  notify(Event)                    the ones worth a pop-up (EventStream decides, with its 12 h quiet)
  finished()                       after ``shutdown()``: the thread has stopped and the lock is free

Pausing is remembered in the database, so a paused app stays paused after a restart. On resume,
the slot times that passed during the pause are skipped (not posted late, not reported as missed).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal, Slot

from itposts import paths
from itposts.db import Store, open_db
from itposts.events import EventStream
from itposts.log import get_logger
from itposts.runlock import AlreadyRunning, RunLock

log = get_logger()

TICK_MS = 30_000
PAUSED_KEY = "posting_paused"

STARTING, ON, PAUSED, BLOCKED, ERROR = "starting", "on", "paused", "blocked", "error"

MESSAGES = {
    STARTING: "Starting…",
    PAUSED: "Posting is paused. Nothing is posted until you resume.",
    BLOCKED: "Posting is done by another copy (probably “itposts run” in a PowerShell window). "
             "Close it and the app takes over within 30 seconds.",
    ERROR: "Something went wrong while posting; trying again in 30 seconds. Details are in the log.",
}


class PostingWorker(QObject):
    event = Signal(object)
    notify = Signal(object)
    status = Signal(str, str)
    stopped = Signal()

    def __init__(self, db_path: Path, make_scheduler: Callable[[Store], object], lock_path: Path,
                 interval_ms: int, clock: Callable[[], datetime],
                 load_settings: Callable[[], paths.Settings] = paths.Settings.load):
        super().__init__()
        self.load_settings = load_settings
        self.db_path, self.make_scheduler, self.lock_path = db_path, make_scheduler, lock_path
        self.interval_ms, self.clock = interval_ms, clock
        self._store: Store | None = None
        self._stream: EventStream | None = None
        self._sched = None
        self._lock: RunLock | None = None
        self._timer: QTimer | None = None
        self._paused = False
        self._pruned_on = None

    @Slot()
    def start(self) -> None:
        self._store = open_db(self.db_path)
        self._paused = self._store.get_state(PAUSED_KEY) == "1"
        self._stream = EventStream(self._store, notify=self.notify.emit)
        self._stream.subscribe(self.event.emit)
        self._timer = QTimer(self)
        self._timer.setInterval(self.interval_ms)
        self._timer.timeout.connect(self.tick)
        self._timer.start()
        self.tick()

    @Slot()
    def tick(self) -> None:
        if self._store is None:
            return
        if self._paused:
            self.status.emit(PAUSED, MESSAGES[PAUSED])
            return
        if not self._take_lock():
            self.status.emit(BLOCKED, MESSAGES[BLOCKED])
            return
        try:
            if self._sched is None:
                self._sched = self.make_scheduler(self._store)
            self._stream.notify_posted = self.load_settings().notify_on_post   # Settings may change it
            self._stream.emit(self._sched.tick())
            now = self.clock()
            if self._pruned_on != now.date():
                self._stream.prune(now)
                self._pruned_on = now.date()
        except Exception:  # noqa: BLE001 - posting must keep going; the scheduler retries
            log.exception("the background posting failed; trying again next time")
            self.status.emit(ERROR, MESSAGES[ERROR])
            return
        self.status.emit(ON, f"Checks every 30 seconds; last checked at {self.clock():%H:%M}.")

    @Slot(bool)
    def set_paused(self, paused: bool) -> None:
        if self._store is None or paused == self._paused:
            return
        self._paused = paused
        self._store.set_state(PAUSED_KEY, "1" if paused else "0")
        if paused:
            log.info("posting paused")
        else:
            # the times that passed during the pause are skipped, not caught up
            self._store.set_state("last_tick", self.clock().replace(microsecond=0).isoformat())
            log.info("posting resumed")
        self.tick()

    def _take_lock(self) -> bool:
        if self._lock is None:
            try:
                self._lock = RunLock(self.lock_path).__enter__()
            except AlreadyRunning:
                return False
            log.info("background posting started")
        return True

    @Slot()
    def stop(self) -> None:
        if self._timer is not None:
            self._timer.stop()
        if self._lock is not None:
            self._lock.__exit__(None, None, None)
            self._lock = None
        if self._store is not None:
            self._store.close()
            self._store = None
        self.stopped.emit()


class PostingEngine(QObject):
    status_changed = Signal(str, str)
    event = Signal(object)
    notify = Signal(object)
    finished = Signal()

    _set_paused = Signal(bool)
    _stop = Signal()
    _check = Signal()

    def __init__(self, db_path: Path, make_scheduler: Callable[[Store], object], lock_path: Path, *,
                 interval_ms: int = TICK_MS, clock: Callable[[], datetime] = datetime.now,
                 parent: QObject | None = None):
        super().__init__(parent)
        self.state, self.message = STARTING, MESSAGES[STARTING]
        self._thread = QThread()
        self._thread.setObjectName("posting")
        self.worker = PostingWorker(db_path, make_scheduler, lock_path, interval_ms, clock)
        self.worker.moveToThread(self._thread)
        self._thread.started.connect(self.worker.start)
        self._set_paused.connect(self.worker.set_paused)
        self._stop.connect(self.worker.stop)
        self._check.connect(self.worker.tick)
        self.worker.status.connect(self._on_status)
        self.worker.event.connect(self.event)
        self.worker.notify.connect(self.notify)
        # direct: quitting the thread must work even after the window's event loop has ended
        self.worker.stopped.connect(self._thread.quit, Qt.ConnectionType.DirectConnection)
        self._thread.finished.connect(self._on_finished)
        self._shutting_down = False

    def start(self) -> None:
        self._thread.start()

    def pause(self, paused: bool = True) -> None:
        self._set_paused.emit(paused)

    def resume(self) -> None:
        self.pause(False)

    def check_now(self) -> None:
        """Check for due posts at once (after "Post now"), not at the next 30-second tick."""
        self._check.emit()

    @property
    def paused(self) -> bool:
        return self.state == PAUSED

    @property
    def running(self) -> bool:
        return self._thread.isRunning()

    def shutdown(self) -> None:
        """Stop after the current post (if any) is finished; ``finished`` follows."""
        if self._shutting_down:
            return
        self._shutting_down = True
        if self._thread.isRunning():
            self._stop.emit()
        else:
            QTimer.singleShot(0, self.finished.emit)

    def wait(self, ms: int = 10_000) -> bool:
        return self._thread.wait(ms)

    @Slot(str, str)
    def _on_status(self, state: str, message: str) -> None:
        self.state, self.message = state, message
        self.status_changed.emit(state, message)

    @Slot()
    def _on_finished(self) -> None:
        log.info("background posting stopped")
        self.finished.emit()
