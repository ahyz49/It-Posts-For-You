"""One copy of the app at a time: a second start just brings the open window to the front."""

from __future__ import annotations

import ctypes
import getpass
import hashlib
import sys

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


def ask_running_copy_to_show(name: str, timeout_ms: int = 500) -> bool:
    """True if another copy is running (it has been asked to show its window)."""
    sock = QLocalSocket()
    sock.connectToServer(name)
    if not sock.waitForConnected(timeout_ms):
        return False
    allow_other_window_to_take_focus()
    sock.write(b"show\n")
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
            if b"show" in bytes(sock.readAll()):
                if sock.state() == QLocalSocket.LocalSocketState.ConnectedState:
                    sock.write(b"ok\n")
                    sock.flush()
                self.show_requested.emit()
            if sock.state() == QLocalSocket.LocalSocketState.UnconnectedState:
                self._sockets.remove(sock)
                sock.deleteLater()
