"""Makes sure only one copy of the scheduler runs, so two copies can never post the same thing."""

from __future__ import annotations

import os
import sys
from pathlib import Path


class AlreadyRunning(Exception):
    pass


class RunLock:
    """Holds an OS lock on a file while the scheduler runs. Windows releases it automatically if
    the app is closed or crashes, so a stale lock can't block the next start."""

    def __init__(self, path: Path):
        self.path, self._f = path, None

    def __enter__(self) -> RunLock:
        f = open(self.path, "a+b")  # noqa: SIM115 - held open on purpose while running
        try:
            f.seek(0)
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            raise AlreadyRunning("IT Posts For You is already running (another window or the tray). "
                                 "Close that one first.") from None
        f.truncate(0)
        f.write(str(os.getpid()).encode())
        f.flush()
        self._f = f
        return self

    def __exit__(self, *_) -> None:
        if self._f is not None:
            if sys.platform == "win32":
                import msvcrt

                try:
                    self._f.seek(0)
                    msvcrt.locking(self._f.fileno(), msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
            self._f.close()
            self._f = None
