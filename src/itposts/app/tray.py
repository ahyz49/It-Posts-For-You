"""The tray icon: Open, Pause/Resume posting, Quit, and the pop-up notifications.

Closing the window only hides it; posting goes on until Quit. Where Windows has no tray (or in
tests), closing the window quits, and notifications fall back to the Phase 1 PowerShell pop-up.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, Slot
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from itposts import APP_NAME
from itposts.app.engine import PAUSED
from itposts.app.window import MainWindow, app_icon
from itposts.events import Event
from itposts.notify import windows_notifier

HIDDEN_HINT = ("Still posting in the background. Click the tray icon to open the window, "
               "or right-click it to quit.")


class Tray(QObject):
    def __init__(self, window: MainWindow, engine, *, quit_app: Callable[[], None],
                 available: bool | None = None, fallback_notify: Callable[[Event], None] = windows_notifier,
                 parent: QObject | None = None):
        super().__init__(parent)
        self.window, self.engine, self.quit_app = window, engine, quit_app
        self.available = QSystemTrayIcon.isSystemTrayAvailable() if available is None else available
        self.fallback_notify = fallback_notify
        self.quitting = False
        self._hinted = False

        self.icon = QSystemTrayIcon(app_icon(), self)
        self.icon.setToolTip(APP_NAME)
        self.menu = QMenu()
        self.open_action = self.menu.addAction(f"Open {APP_NAME}")
        self.pause_action = self.menu.addAction("Pause posting")
        self.menu.addSeparator()
        self.quit_action = self.menu.addAction("Quit (stops posting)")
        self.icon.setContextMenu(self.menu)

        self.open_action.triggered.connect(window.bring_to_front)
        self.pause_action.triggered.connect(self.toggle_pause)
        self.quit_action.triggered.connect(self.quit)
        self.icon.activated.connect(self._activated)
        engine.status_changed.connect(self._on_status)
        engine.notify.connect(self.show_event)
        engine.finished.connect(self._engine_finished)
        window.hidden_to_tray.connect(self._hidden)
        window.closing.connect(self.quit)
        window.quit_requested.connect(self.quit)
        window.close_to_tray = self.available
        self._on_status(engine.state, engine.message)
        if self.available:
            self.icon.show()

    @Slot()
    def toggle_pause(self) -> None:
        self.engine.pause(not self.engine.paused)

    @Slot()
    def quit(self) -> None:
        if self.quitting:
            return
        self.quitting = True
        self.window.close_to_tray = False
        self.window.save_state()
        self.window.hide()
        self.engine.shutdown()      # finishes a post in progress first; then _engine_finished

    @Slot()
    def _engine_finished(self) -> None:
        self.icon.hide()
        self.quit_app()

    @Slot(object)
    def show_event(self, event: Event) -> None:
        if not self.available:
            self.fallback_notify(event)
            return
        icon = (QSystemTrayIcon.MessageIcon.Warning if event.needs_attention
                else QSystemTrayIcon.MessageIcon.Information)
        self.icon.showMessage(f"{APP_NAME}: {event.title}", event.message, icon, 10_000)

    @Slot(object)
    def show_update(self, release) -> None:
        if self.available:
            self.icon.showMessage(f"{APP_NAME}: a new version is out",
                                  f"Version {release.version} is available. Open the app and click "
                                  "Download on the Home screen.",
                                  QSystemTrayIcon.MessageIcon.Information, 15_000)

    @Slot(str, str)
    def _on_status(self, state: str, message: str) -> None:
        self.pause_action.setText("Resume posting" if state == PAUSED else "Pause posting")
        self.icon.setToolTip(f"{APP_NAME}\n{message}"[:120])

    @Slot()
    def _hidden(self) -> None:
        if not self._hinted:
            self._hinted = True
            self.icon.showMessage(APP_NAME, HIDDEN_HINT, QSystemTrayIcon.MessageIcon.Information, 8_000)

    def _activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.window.bring_to_front()
