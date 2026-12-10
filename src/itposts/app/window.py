"""The main window: a sidebar on the left, the chosen screen on the right."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

from PySide6.QtCore import QSettings, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QScrollArea,
    QStackedWidget,
    QWidget,
)

from itposts import APP_NAME, __version__, paths
from itposts.app.activity import unseen_count
from itposts.app.context import AppContext
from itposts.app.keys import bind, shortcuts_html
from itposts.app.screens import SCREENS, STATUS_TITLES, Screen
from itposts.app.wizard import SetupWizard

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
QLabel#section { font-size: 16px; font-weight: 600; padding-top: 14px; }
QLabel#hint { color: #8a94a3; font-size: 13px; }
QFrame#statusCard { background: white; border: 1px solid #dde3ea; border-radius: 8px; }
QFrame#statusCard[state="on"] { border-left: 6px solid #2e9e5b; }
QFrame#statusCard[state="paused"] { border-left: 6px solid #e0a100; }
QFrame#statusCard[state="blocked"], QFrame#statusCard[state="error"] { border-left: 6px solid #d64545; }
QFrame#statusCard[state="starting"] { border-left: 6px solid #8a94a3; }
QLabel#statusTitle { font-size: 17px; font-weight: 600; }
QFrame#pageCard { background: white; border: 1px solid #dde3ea; border-radius: 8px; }
QFrame#pageCard[health="ok"] { border-left: 6px solid #2e9e5b; }
QFrame#pageCard[health="warning"] { border-left: 6px solid #e0a100; }
QFrame#pageCard[health="problem"] { border-left: 6px solid #d64545; }
QFrame#pageCard[health="unknown"] { border-left: 6px solid #8a94a3; }
QLabel#pageName { font-size: 17px; font-weight: 600; }
QLabel#pageStatus { font-size: 14px; font-weight: 600; }
QLabel#pageStatus[health="ok"] { color: #2e7d4f; }
QLabel#pageStatus[health="warning"] { color: #9a6b00; }
QLabel#pageStatus[health="problem"] { color: #c03535; }
QLabel#pageStatus[health="unknown"] { color: #6b7480; }
QLabel#pageNotes { color: #3d4652; font-size: 13px; }
QLabel#wizardNote { color: #3d4652; font-size: 13px; padding-top: 4px; }
QFrame#postCard { background: white; border: 1px solid #dde3ea; border-radius: 8px; }
QFrame#updateCard { background: #e8f1fe; border: 1px solid #b9d3f7; border-left: 6px solid #1877f2;
                    border-radius: 8px; }
QLabel#postTitle { font-size: 15px; font-weight: 600; }
QLabel#postText { font-size: 14px; color: #1f2a3a; }
QListWidget#queueList, QListWidget#itemList, QListWidget#usedList { background: white;
    border: 1px solid #dde3ea; border-radius: 8px; font-size: 13px; }
QListWidget#queueList::item { padding: 8px 10px; border-bottom: 1px solid #eef1f4; }
QListWidget#itemList::item, QListWidget#usedList::item { padding: 4px 6px; }
QListWidget#queueList::item:selected, QListWidget#itemList::item:selected,
QListWidget#usedList::item:selected { background: #dbe9fd; color: black; }
QListWidget[role="list"] { background: white; border: 1px solid #dde3ea; border-radius: 8px;
                           font-size: 13px; }
QListWidget[role="list"]::item { padding: 6px 10px; }
"""


def app_icon() -> QIcon:
    return QIcon(str(ASSETS / ("icon.ico" if (ASSETS / "icon.ico").exists() else "icon.png")))


SCROLLING = {"Settings"}     # taller than a small laptop screen: scrolls instead of growing the window


def _scrolling(screen: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidget(screen)
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    return area


class MainWindow(QMainWindow):
    hidden_to_tray = Signal()   # the close button was used while a tray icon keeps the app running
    closing = Signal()          # the window really closes (no tray): the app should quit
    quit_requested = Signal()   # Ctrl+Q: quit the whole app (the tray stops posting first)

    def __init__(self, store, settings_file: Path | None = None, ctx: AppContext | None = None):
        super().__init__()
        self.close_to_tray = False
        self.ctx = ctx or AppContext()
        self.engine = None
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
            screen = cls(store, self.ctx)
            self.screens[name] = screen
            self.stack.addWidget(_scrolling(screen) if name in SCROLLING else screen)
        self.sidebar.currentRowChanged.connect(self._show_row)
        self.wizard = None
        self.screens["Pages"].wizard_requested.connect(self.open_wizard)
        self.screens["Activity"].seen_changed.connect(self.update_badge)
        self.screens["Home"].seen_changed.connect(self.update_badge)
        self.screens["Settings"].shortcuts_requested.connect(self.show_shortcuts)
        self._keys()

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

        self._minute = QTimer(self)          # "coming up" moves on even when nothing happens
        self._minute.setInterval(60_000)
        self._minute.timeout.connect(self._refresh_current)
        self._minute.start()
        self.update_badge()

    def _keys(self) -> None:
        for n, (name, _cls) in enumerate(SCREENS, 1):
            bind(self, f"Ctrl+{n}", lambda name=name: self.go_and_focus(name))
        bind(self, "F5", lambda: self._refresh_current())
        bind(self, "F1", lambda: self.show_shortcuts())
        bind(self, "Ctrl+W", lambda: self.close())
        bind(self, "Ctrl+Q", lambda: self.ask_quit())

    def ask_quit(self) -> None:
        if self.confirm("Quit", f"Quit {APP_NAME}? Nothing is posted until you start it again."):
            self.quit_requested.emit()

    def confirm(self, title: str, text: str) -> bool:     # tests replace this
        answer = QMessageBox.question(self, title, text, QMessageBox.StandardButton.Yes
                                      | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        return answer == QMessageBox.StandardButton.Yes

    def go_and_focus(self, name: str) -> None:
        """Ctrl+number: show the screen with the keyboard on its first box or list."""
        self.go(name)
        screen = self.screens[name]
        target = screen.nextInFocusChain()
        while target is not screen and not (screen.isAncestorOf(target) and target.isVisible()
                                            and target.isEnabled()
                                            and target.focusPolicy() & Qt.FocusPolicy.TabFocus):
            target = target.nextInFocusChain()
        (target if target is not screen else self.sidebar).setFocus(Qt.FocusReason.ShortcutFocusReason)

    def show_shortcuts(self) -> None:
        box = QMessageBox(QMessageBox.Icon.NoIcon, f"{APP_NAME}: keyboard shortcuts", shortcuts_html(),
                          QMessageBox.StandardButton.Close, self)
        box.setTextFormat(Qt.TextFormat.RichText)
        box.exec()

    # updates --------------------------------------------------------------------
    def attach_updates(self, watcher) -> None:
        settings = self.screens["Settings"]
        watcher.changed.connect(self.screens["Home"].show_update)
        watcher.result.connect(settings.show_update_result)
        settings.update_check_requested.connect(lambda: watcher.maybe_check(force=True))

    # setup wizard ---------------------------------------------------------------
    def open_wizard(self) -> None:
        if self.wizard is not None and self.wizard.isVisible():
            self.wizard.raise_()
            self.wizard.activateWindow()
            return
        self.wizard = SetupWizard(self.store, self.ctx, self)
        self.wizard.finished.connect(self._wizard_closed)
        self.wizard.show()

    def _wizard_closed(self, _result: int) -> None:
        if self.wizard.connected:
            self.screens["Pages"].connected()
            self.screens["Home"].refresh()
        self.wizard.deleteLater()
        self.wizard = None

    # background posting ---------------------------------------------------------
    def attach_engine(self, engine) -> None:
        self.engine = engine
        home = self.screens["Home"]
        engine.status_changed.connect(self._on_status)
        engine.event.connect(lambda _e: self._refresh_current())
        home.pause_requested.connect(engine.pause)
        self.screens["Upcoming"].check_now_requested.connect(engine.check_now)
        self._on_status(engine.state, engine.message)

    def _on_status(self, state: str, message: str) -> None:
        self.screens["Home"].set_status(state, message)
        title = STATUS_TITLES.get(state, state)
        self.statusBar().showMessage(f"{APP_NAME} {__version__}   •   {title}. {message}")

    def _refresh_current(self) -> None:
        if not self.isVisible():             # hidden in the tray: brought up to date when shown
            return
        self.screens[self.current()].refresh()
        self.update_badge()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt's name
        super().showEvent(event)
        self.update_badge()

    def update_badge(self) -> None:
        """The number of new things that need the user, next to "Activity" in the sidebar."""
        row = [n for n, _ in SCREENS].index("Activity")
        n = unseen_count(self.store)
        self.sidebar.item(row).setText(f"Activity  ({n})" if n else "Activity")

    # navigation ---------------------------------------------------------------
    def go(self, name: str) -> None:
        self.sidebar.setCurrentRow([n for n, _ in SCREENS].index(name))

    def current(self) -> str:
        return SCREENS[self.stack.currentIndex()][0]

    def _show_row(self, row: int) -> None:
        if row < 0:
            return
        self.stack.setCurrentIndex(row)
        self.screens[self.current()].refresh()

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
        if self.close_to_tray:
            event.ignore()
            self.hide()
            self.hidden_to_tray.emit()
            return
        super().closeEvent(event)
        self.closing.emit()
