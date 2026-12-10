"""One copy of the app at a time: a second start just brings the open window to the front.

The running copy also answers "quit" (the installer uses ``--quit`` to close it before an update
or uninstall), and on Windows holds a named mutex, which is how the installer tells it is running.
"""

from __future__ import annotations

import ctypes
import getpass
import hashlib
import sys
import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


def server_name(tag: str = "") -> str:
    """Per Windows user, so two people logged in to one PC each get their own app."""
    try:
        user = getpass.getuser()
    except Exception:  # noqa: BLE001 - no user name available: one name for everyone
        user = "user"
    return "ITPostsForYou-" + hashlib.sha1(f"{user}|{tag}".encode()).hexdigest()[:12]


def allow_other_window_to_take_focus() -> None:
    """Windows only lets the program the user just started bring a window to the front. The second
    start (which the user did just start) passes that right on, so the open copy may use it."""
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.AllowSetForegroundWindow(-1)   # ASFW_ANY
        except Exception:  # noqa: BLE001 - at worst the taskbar button flashes instead
            pass


MUTEX_NAME = "ITPostsForYouRunning"     # the installer's AppMutex: keep the two in step
_mutex = None


def hold_mutex() -> None:
    """Windows: a named mutex that exists while the app runs (released by Windows on exit)."""
    global _mutex
    if sys.platform == "win32" and _mutex is None:
        try:
            _mutex = ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX_NAME)
        except Exception:  # noqa: BLE001 - only the installer's "app is running" check needs it
            _mutex = None


def mutex_exists() -> bool:
    if sys.platform != "win32":
        return False
    synchronize = 0x00100000
    handle = ctypes.windll.kernel32.OpenMutexW(synchronize, False, MUTEX_NAME)
    if handle:
        ctypes.windll.kernel32.CloseHandle(handle)
    return bool(handle)


def is_running(name: str, timeout_ms: int = 300) -> bool:
    sock = QLocalSocket()
    sock.connectToServer(name)
    running = sock.waitForConnected(timeout_ms)
    if running:
        sock.disconnectFromServer()
    return running


def ask_running_copy_to_show(name: str, timeout_ms: int = 500) -> bool:
    """True if another copy is running (it has been asked to show its window)."""
    allow_other_window_to_take_focus()
    return _send(name, b"show", timeout_ms)


def ask_running_copy_to_quit(name: str, wait_s: float = 60.0) -> bool:
    """Ask a running copy to quit (it finishes a post in progress first) and wait until it has.
    True when no copy is running any more."""
    if not _send(name, b"quit", 500):
        return True
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        if not is_running(name) and not mutex_exists():     # the process itself has ended too
            return True
        time.sleep(0.25)
    return False


def _send(name: str, message: bytes, timeout_ms: int) -> bool:
    sock = QLocalSocket()
    sock.connectToServer(name)
    if not sock.waitForConnected(timeout_ms):
        return False
    sock.write(message + b"\n")
    sock.flush()
    sock.waitForBytesWritten(timeout_ms)
    # Wait for the reply before leaving: on Windows a pipe closed straight after a write can
    # lose the message before the running copy reads it.
    sock.waitForReadyRead(max(timeout_ms, 2000))
    sock.disconnectFromServer()
    return True


class SingleInstance(QObject):
    """Listens for later starts of the app and emits ``show_requested`` for each."""

    show_requested = Signal()
    quit_requested = Signal()

    def __init__(self, name: str, parent: QObject | None = None):
        super().__init__(parent)
        self._sockets: list[QLocalSocket] = []
        self.server = QLocalServer(self)
        QLocalServer.removeServer(name)   # clears a stale socket left by a crash (Linux/macOS)
        self.server.listen(name)
        self.server.newConnection.connect(self._on_connection)

    def _on_connection(self) -> None:
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            self._sockets.append(sock)
            sock.readyRead.connect(self._read_all)
            sock.disconnected.connect(self._read_all)
        self._read_all()   # a quick caller may have written and left already

    def _read_all(self) -> None:
        for sock in list(self._sockets):
            data = bytes(sock.readAll())
            if data and sock.state() == QLocalSocket.LocalSocketState.ConnectedState:
                sock.write(b"ok\n")
                sock.flush()
            if b"quit" in data:
                self.quit_requested.emit()
            elif b"show" in data:
                self.show_requested.emit()
            if sock.state() == QLocalSocket.LocalSocketState.UnconnectedState:
                self._sockets.remove(sock)
                sock.deleteLater()
