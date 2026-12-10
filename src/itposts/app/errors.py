"""Problems in plain words, and a catcher for the unexpected ones.

``plain_error(e)`` turns any exception into one or two sentences a non-technical person can act
on. The app's own errors (library, media, Facebook connection, scheduling) are already written
for the user and pass through; technical ones (database busy, disk full, a file in use, Windows
Credential Manager) get a plain explanation; anything else says that something unexpected
happened and where the details are. Secrets are always blanked out.

``install_crash_handler`` catches anything the code didn't expect, anywhere in the app: the full
details go to the log file and the user sees a short, friendly message instead of the app
vanishing. Posting carries on.
"""

from __future__ import annotations

import errno
import faulthandler
import re
import sqlite3
import sys
import threading
import time
import traceback
from collections.abc import Callable
from pathlib import Path

from itposts import APP_NAME
from itposts.facebook.connect import ConnectError
from itposts.facebook.graph import GraphError
from itposts.library import LibraryError
from itposts.log import get_logger, redact
from itposts.media import MediaError
from itposts.platform import PublishError
from itposts.runlock import AlreadyRunning
from itposts.vault import VaultUnavailableError

log = get_logger()

LOG_HINT = "The details are in the log file (Activity → Open log folder)."
UNEXPECTED = "Something unexpected went wrong. " + LOG_HINT
# errors whose message the app wrote for the user
_OWN = (LibraryError, MediaError, ConnectError, PublishError, AlreadyRunning, ValueError)


def sentence(text: str) -> str:
    text = text.strip()
    if not text:
        return text
    first = text.split(maxsplit=1)[0]
    if first.isalpha():                     # not a file name like "notes.txt", which stays as it is
        text = text[0].upper() + text[1:]
    return text if text[-1] in ".!?…" else text + "."


def plain_error(e: BaseException) -> str:
    return redact(_plain(e))


def _plain(e: BaseException) -> str:
    if isinstance(e, GraphError):
        return e.friendly()
    if isinstance(e, VaultUnavailableError):
        return ("Windows Credential Manager, where the Facebook connection is kept safe, couldn't be "
                "opened. Restart the PC and try again; if it keeps happening, reconnect the Page.")
    if isinstance(e, sqlite3.OperationalError):
        text = str(e).lower()
        if "locked" in text or "busy" in text:
            return ("The app's data was busy for a moment (perhaps the command-line tool is running). "
                    "Please try again.")
        if "disk" in text or "full" in text:
            return "The disk is full, so nothing could be saved. Free some space and try again."
        return "The app couldn't read or save its data. " + LOG_HINT
    if isinstance(e, sqlite3.DatabaseError):
        return "The app's data file couldn't be read. " + LOG_HINT
    if isinstance(e, _OWN):
        return sentence(str(e)) or UNEXPECTED
    if isinstance(e, OSError):
        return _plain_os(e)
    if isinstance(e, MemoryError):
        return "The PC ran out of memory. Close some programs and try again."
    return UNEXPECTED


def _plain_os(e: OSError) -> str:
    name = re.split(r"[\\/]", str(e.filename))[-1] if e.filename else ""   # Windows or not
    if isinstance(e, FileNotFoundError):
        return f"The file {name} wasn't found. Was it moved or deleted?" if name else \
            "A file wasn't found. Was it moved or deleted?"
    if isinstance(e, PermissionError):
        what = f"the file {name}" if name else "a file"
        return f"Windows didn't allow access to {what}. Is it open in another program?"
    if e.errno == errno.ENOSPC:
        return "The disk is full. Free some space and try again."
    if isinstance(e, (ConnectionError, TimeoutError)):
        return "Couldn't reach the internet. Check the connection and try again."
    reason = e.strerror or str(e)
    return sentence(f"{name}: {reason}" if name else reason) or UNEXPECTED


# the crash catcher ---------------------------------------------------------------------------
Show = Callable[[str], None]


class CrashHandler:
    """Logs every unexpected error in full and shows the user a short message.

    ``show(text)`` displays the message (a dialog in the app; tests record it). At most one
    message every few seconds, so a fault repeating in a loop can't bury the screen in dialogs.
    """

    QUIET_SECONDS = 5.0

    def __init__(self, show: Show, clock: Callable[[], float] = time.monotonic):
        self.show, self.clock = show, clock
        self.last_shown: float | None = None
        self.showing = False
        self.count = 0

    def handle(self, exc_type, exc, tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            return
        self.count += 1
        details = "".join(traceback.format_exception(exc_type, exc, tb))
        log.error("unexpected error (caught by the crash handler):\n%s", details)
        now = self.clock()
        if self.showing or (self.last_shown is not None and now - self.last_shown < self.QUIET_SECONDS):
            return
        self.last_shown = now
        self.showing = True
        try:
            self.show(plain_error(exc))
        except Exception:  # noqa: BLE001 - the message itself failed: the log still has it all
            log.exception("couldn't show the error message")
        finally:
            self.showing = False

    def handle_thread(self, args: threading.ExceptHookArgs) -> None:
        """Errors in plain threads (not Qt's): logged only, they can't open a window."""
        if args.exc_type is SystemExit:
            return
        details = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
        log.error("unexpected error in a background thread:\n%s", details)


_fault_file = None


def install_crash_handler(show: Show, log_dir: Path | None = None) -> CrashHandler:
    """Route every uncaught error to the log and a friendly message (Qt slot errors included)."""
    global _fault_file
    handler = CrashHandler(show)
    sys.excepthook = handler.handle
    threading.excepthook = handler.handle_thread
    if log_dir is not None and _fault_file is None:
        try:                                  # a hard crash inside Qt or ffmpeg's libraries
            log_dir.mkdir(parents=True, exist_ok=True)
            _fault_file = open(log_dir / "crash.log", "a", encoding="utf-8")  # noqa: SIM115 - kept open
            faulthandler.enable(_fault_file)
        except OSError:
            _fault_file = None
    return handler


def crash_message(text: str) -> str:
    return (f"{text}\n\n{APP_NAME} keeps running and posting carries on. If it happens again, "
            "restart the app.")
