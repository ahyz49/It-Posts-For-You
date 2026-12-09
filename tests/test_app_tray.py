"""Tray icon, close-to-tray and the Home screen, with a stand-in for the posting engine."""

from datetime import datetime, timedelta

import pytest
from PySide6.QtCore import QObject, QTimer, Signal

from itposts import db, paths
from itposts.app.tray import Tray
from itposts.app.window import MainWindow
from itposts.db import ItemKind, PostType
from itposts.events import Event, EventKind


class FakeEngine(QObject):
    status_changed = Signal(str, str)
    event = Signal(object)
    notify = Signal(object)
    finished = Signal()

    def __init__(self):
        super().__init__()
        self.state, self.message = "on", "Posting is on."
        self.pauses: list[bool] = []
        self.shutdowns = 0
        self.checks = 0

    def check_now(self):
        self.checks += 1

    @property
    def paused(self):
        return self.state == "paused"

    def pause(self, paused=True):
        self.pauses.append(paused)
        self.set("paused" if paused else "on", "Posting is paused." if paused else "Posting is on.")

    def set(self, state, message):
        self.state, self.message = state, message
        self.status_changed.emit(state, message)

    def shutdown(self):
        self.shutdowns += 1
        QTimer.singleShot(0, self.finished.emit)


@pytest.fixture
def store():
    s = db.open_db(paths.db_path())
    yield s
    s.close()


class App:
    def __init__(self, store, tmp_path, qtbot, available):
        self.engine = FakeEngine()
        self.window = MainWindow(store, settings_file=tmp_path / "window.ini")
        qtbot.addWidget(self.window)
        self.window.attach_engine(self.engine)
        self.quits = 0
        self.popups: list[Event] = []
        self.tray = Tray(self.window, self.engine, quit_app=self._quit, available=available,
                         fallback_notify=self.popups.append)
        self.window.show()

    def _quit(self):
        self.quits += 1


def event(kind=EventKind.QUEUE_EMPTY):
    return Event(kind, "The queue 'Motivation' has no photo left.", datetime.now())


def test_closing_the_window_keeps_posting_in_the_tray(store, tmp_path, qtbot):
    app = App(store, tmp_path, qtbot, available=True)
    app.window.close()
    assert not app.window.isVisible()
    assert app.engine.shutdowns == 0 and app.quits == 0
    app.tray.open_action.trigger()                 # Open from the tray menu
    assert app.window.isVisible()


def test_quit_from_the_tray_stops_posting_then_the_app(store, tmp_path, qtbot):
    app = App(store, tmp_path, qtbot, available=True)
    app.tray.quit_action.trigger()
    qtbot.waitUntil(lambda: app.quits == 1, timeout=2000)
    assert app.engine.shutdowns == 1
    assert not app.window.isVisible()


def test_without_a_tray_closing_the_window_quits(store, tmp_path, qtbot):
    app = App(store, tmp_path, qtbot, available=False)
    app.window.close()
    qtbot.waitUntil(lambda: app.quits == 1, timeout=2000)
    assert app.engine.shutdowns == 1


def test_pause_from_the_tray_and_the_home_screen(store, tmp_path, qtbot):
    app = App(store, tmp_path, qtbot, available=True)
    home = app.window.screens["Home"]
    assert app.tray.pause_action.text() == "Pause posting"
    app.tray.pause_action.trigger()
    assert app.engine.pauses == [True]
    assert app.tray.pause_action.text() == "Resume posting"
    assert home.status_title.text() == "Posting is paused"
    assert home.pause_button.text() == "Resume posting"
    home.pause_button.click()
    assert app.engine.pauses == [True, False]
    assert home.status_title.text() == "Posting is on"
    assert "Posting is on" in app.window.statusBar().currentMessage()


def test_blocked_status_is_explained(store, tmp_path, qtbot):
    app = App(store, tmp_path, qtbot, available=True)
    app.engine.set("blocked", "Posting is done by another copy.")
    home = app.window.screens["Home"]
    assert home.status_title.text() == "Posting is waiting"
    assert home.status_text.text() == "Posting is done by another copy."


def test_pop_ups_fall_back_to_windows_notifications_without_a_tray(store, tmp_path, qtbot):
    app = App(store, tmp_path, qtbot, available=False)
    app.engine.notify.emit(event())
    assert [e.kind for e in app.popups] == [EventKind.QUEUE_EMPTY]
    with_tray = App(store, tmp_path, qtbot, available=True)
    with_tray.engine.notify.emit(event())          # shown by the tray icon instead
    assert with_tray.popups == []


def test_home_shows_whats_coming_and_what_needs_you(store, tmp_path, qtbot):
    page = store.add_page("111", "Ahmad Hussain")
    q = store.add_queue("Motivation")
    store.add_item(ItemKind.TEXT, text="Keep going", queue_id=q)
    every_day = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    store.add_slot(every_day, "09:00", PostType.TEXT, q, [page], "Daily")
    app = App(store, tmp_path, qtbot, available=True)
    home = app.window.screens["Home"]
    home.refresh()
    assert home.coming.count() >= 2
    first = home.coming.item(0).text()
    assert "09:00" in first and "Ahmad Hussain" in first and "Keep going" in first
    assert "⚠" in home.coming.item(1).text()    # only one item: the next day has nothing left
    assert home.alerts.isHidden() and not home.alerts_empty.isHidden()

    store.add_event(datetime.now() - timedelta(minutes=5), EventKind.QUEUE_EMPTY,
                    "Skipped: add more content to 'Motivation'.")
    store.add_event(datetime.now(), EventKind.POSTED, "Posted to Ahmad Hussain.")
    app.engine.event.emit(event(EventKind.POSTED))  # the window refreshes on events
    assert home.alerts.count() == 1                 # only what needs you
    assert "Add more content" in home.alerts.item(0).text()
    home.seen_button.click()
    assert home.alerts.isHidden()


def test_nothing_planned_shows_a_hint(store, tmp_path, qtbot):
    app = App(store, tmp_path, qtbot, available=True)
    home = app.window.screens["Home"]
    assert home.coming.isHidden() and not home.coming_empty.isHidden()


def test_post_now_asks_the_engine_to_check_at_once(store, tmp_path, qtbot):
    app = App(store, tmp_path, qtbot, available=True)
    app.window.screens["Upcoming"].check_now_requested.emit()
    assert app.engine.checks == 1
