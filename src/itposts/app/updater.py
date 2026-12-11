"""Checks for a new version in the background (see itposts.updates) and tells the window.

Shortly after the app starts and then every few hours it looks whether a check is due (at most
one a day) and switched on in Settings. "Check now" in Settings asks at once.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from PySide6.QtCore import QObject, QTimer, Signal

from itposts import __version__, license, paths, updates
from itposts.app.background import run_in_background
from itposts.log import get_logger

log = get_logger()


class UpdateWatcher(QObject):
    changed = Signal()            # what updates.known() says may have changed: refresh Home
    announce = Signal(object)     # a new version, not announced before: one tray pop-up
    result = Signal(str)          # the answer to "Check now", for Settings

    FIRST_DELAY_MS = 20_000
    EVERY_MS = 3 * 60 * 60 * 1000

    def __init__(self, store, fetch: updates.Fetch | None = None, resolve: updates.Resolve | None = None,
                 clock: Callable[[], datetime] = datetime.now,
                 load_settings: Callable[[], paths.Settings] = paths.Settings.load,
                 parent: QObject | None = None):
        super().__init__(parent)
        self.store, self.clock, self.load_settings = store, clock, load_settings
        self.fetch = fetch or updates._download
        self.resolve = resolve or updates._resolve
        self.checking = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.maybe_check)

    def start(self) -> None:
        QTimer.singleShot(self.FIRST_DELAY_MS, self.maybe_check)
        self.timer.start(self.EVERY_MS)

    def switched_on(self) -> bool:
        return self.load_settings().check_for_updates and license.enabled("updates.check")

    def maybe_check(self, force: bool = False) -> bool:
        """Start a check if one is due (or ``force``). True if one started."""
        if self.checking:
            return False
        if not force and not (self.switched_on() and updates.due(self.store, self.clock())):
            return False
        self.checking = True
        fetch, resolve = self.fetch, self.resolve
        run_in_background(lambda: updates.latest(fetch, resolve), lambda r: self._done(r, force),
                          lambda e: self._failed(e, force))
        return True

    def _done(self, release: updates.Release | None, force: bool) -> None:
        self.checking = False
        updates.remember(self.store, self.clock(), release)
        newer = updates.known(self.store)
        log.info("update check: latest %s, this is %s", release.version if release else "none", __version__)
        self.changed.emit()
        if newer is not None:
            if updates.should_announce(self.store, newer):
                updates.announced(self.store, newer)
                self.announce.emit(newer)
            text = f"Version {newer.version} is available (you have {__version__})."
        else:
            text = f"You have the newest version ({__version__})."
        if force:
            self.result.emit(text)

    def _failed(self, error: BaseException, force: bool) -> None:
        self.checking = False
        log.info("update check didn't work: %s", error)
        if force:
            msg = str(error) if isinstance(error, updates.UpdateError) else "The check didn't work."
            self.result.emit(f"Couldn't check: {msg}")
