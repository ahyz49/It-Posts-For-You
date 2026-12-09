"""Run slow work (Facebook calls, media) off the window's thread, so the window never freezes.

    run_in_background(fn, on_done, on_failed)

``fn`` runs in Qt's thread pool; ``on_done(result)`` or ``on_failed(exception)`` then runs in the
window's thread. ``fn`` must not touch widgets or the window's database connection (open its own).
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from itposts.log import get_logger

log = get_logger()


class Task(QObject):
    done = Signal(object)
    failed = Signal(object)


class _Runnable(QRunnable):
    def __init__(self, fn: Callable[[], object], task: Task):
        super().__init__()
        self.fn, self.task = fn, task

    def run(self) -> None:
        try:
            result = self.fn()
        except Exception as e:  # noqa: BLE001 - reported to the window instead
            log.exception("background work failed")
            self._report(self.task.failed, e)
        else:
            self._report(self.task.done, result)

    @staticmethod
    def _report(signal, value) -> None:
        try:
            signal.emit(value)
        except RuntimeError:     # the app closed meanwhile: nobody is waiting for the answer
            pass


_running: set[Task] = set()     # keeps each Task alive until it has reported


def run_in_background(fn: Callable[[], object], on_done: Callable[[object], None],
                      on_failed: Callable[[BaseException], None] | None = None) -> Task:
    task = Task()
    _running.add(task)
    task.done.connect(on_done)
    if on_failed is not None:
        task.failed.connect(on_failed)
    task.done.connect(lambda _r: _running.discard(task))
    task.failed.connect(lambda _e: _running.discard(task))
    QThreadPool.globalInstance().start(_Runnable(fn, task))
    return task
