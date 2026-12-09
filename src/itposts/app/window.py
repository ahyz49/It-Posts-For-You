"""The main window: a sidebar on the left, the chosen screen on the right."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

from PySide6.QtCore import QSettings, QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QStackedWidget,
    QWidget,
)

from itposts import APP_NAME, __version__, paths
from itposts.app.screens import SCREENS, Screen

ASSETS = Path(__file__).parent / "assets"

STYLE = """
QListWidget#sidebar { background: #1f2a3a; color: #e8edf3; border: none; font-size: 15px;
                      padding-top: 12px; outline: 0; }
QListWidget#sidebar::item { padding: 10px 18px; border-left: 4px solid transparent; }
QListWidget#sidebar::item:selected { background: #2d3d54; color: white; border-left: 4px solid #1877f2; }
QListWidget#sidebar::item:hover:!selected { background: #26344a; }
QLabel#heading { font-size: 24px; font-weight: 600; }
QLabel#subtitle { color: #5a6573; font-size: 14px; }
QLabel#placeholder { color: #8a94a3; font-size: 14px; padding-top: 18px; }
"""


def app_icon() -> QIcon:
    return QIcon(str(ASSETS / ("icon.ico" if (ASSETS / "icon.ico").exists() else "icon.png")))


class MainWindow(QMainWindow):
    def __init__(self, store, settings_file: Path | None = None):
        super().__init__()
        self.store = store
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.setMinimumSize(QSize(860, 560))
        self.setStyleSheet(STYLE)

        self.sidebar = QListWidget()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(190)
        self.stack = QStackedWidget()
        self.screens: dict[str, Screen] = {}
        for name, cls in SCREENS:
            QListWidgetItem(name, self.sidebar)
            screen = cls(store)
            self.screens[name] = screen
            self.stack.addWidget(screen)
        self.sidebar.currentRowChanged.connect(self._show_row)

        body = QWidget()
        row = QHBoxLayout(body)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.sidebar)
        row.addWidget(self.stack, 1)
        self.setCentralWidget(body)
        self.statusBar().showMessage(f"{APP_NAME} {__version__}")

        ini = settings_file or paths.app_dir() / "window.ini"
        self._prefs = QSettings(str(ini), QSettings.Format.IniFormat)
        self._restore()

    # navigation ---------------------------------------------------------------
    def go(self, name: str) -> None:
        self.sidebar.setCurrentRow([n for n, _ in SCREENS].index(name))

    def current(self) -> str:
        return SCREENS[self.stack.currentIndex()][0]

    def _show_row(self, row: int) -> None:
        if row < 0:
            return
        self.stack.setCurrentIndex(row)
        self.stack.currentWidget().refresh()

    def bring_to_front(self) -> None:
        """Show the window on top, un-minimized; a maximized window stays maximized."""
        if not self.isVisible():
            self.show()
        state = self.windowState() & ~Qt.WindowState.WindowMinimized
        self.setWindowState(state | Qt.WindowState.WindowActive)
        self.raise_()
        self.activateWindow()
        if sys.platform == "win32":
            try:
                ctypes.windll.user32.SetForegroundWindow(int(self.winId()))
            except Exception:  # noqa: BLE001 - at worst the taskbar button flashes instead
                pass

    # remembering size and place ------------------------------------------------
    def _restore(self) -> None:
        geometry = self._prefs.value("geometry")
        if geometry is None or not self.restoreGeometry(geometry):
            self.resize(1080, 700)
        last = self._prefs.value("screen", "Home")
        self.go(last if last in self.screens else "Home")

    def save_state(self) -> None:
        self._prefs.setValue("geometry", self.saveGeometry())
        self._prefs.setValue("screen", self.current())
        self._prefs.sync()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt's name
        self.save_state()
        super().closeEvent(event)
