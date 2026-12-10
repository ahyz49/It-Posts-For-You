"""Polish: plain-language errors, the crash catcher, keyboard shortcuts, empty-screen hints, Tab order."""

import errno
import logging
import sqlite3
import sys

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QComboBox, QHeaderView, QPushButton

from itposts import paths
from itposts.app import main as app_main
from itposts.app.base import empty_hint
from itposts.app.errors import UNEXPECTED, CrashHandler, install_crash_handler, plain_error, sentence
from itposts.app.keys import SHORTCUTS, shortcuts_html
from itposts.app.screens import SCREENS
from itposts.app.window import MainWindow
from itposts.db import ItemKind, PostType, open_db
from itposts.facebook.graph import GraphError
from itposts.library import LibraryError
from itposts.log import register_secret
from itposts.vault import VaultUnavailableError


@pytest.fixture
def store():
    s = open_db(paths.db_path())
    yield s
    s.close()


@pytest.fixture
def window(store, qtbot, tmp_path):
    w = MainWindow(store, settings_file=tmp_path / "w.ini")
    qtbot.addWidget(w)
    w.show()
    w.activateWindow()
    qtbot.waitExposed(w)
    yield w
    w._minute.stop()                    # nothing may touch the database once the test has closed it
    w.close()
    w.deleteLater()


# plain-language errors -------------------------------------------------------------------
@pytest.mark.parametrize("error, expected", [
    (GraphError("x", type="network"), "Couldn't reach Facebook"),
    (GraphError("Session expired", code=190), "Reconnect the Page"),
    (sqlite3.OperationalError("database is locked"), "was busy for a moment"),
    (sqlite3.OperationalError("database or disk is full"), "The disk is full"),
    (PermissionError(13, "Access is denied", r"C:\Users\cp\photo.jpg"),
     "Windows didn't allow access to the file photo.jpg. Is it open in another program?"),
    (FileNotFoundError(2, "No such file", "/x/clip.mp4"), "The file clip.mp4 wasn't found."),
    (OSError(errno.ENOSPC, "No space left on device"), "The disk is full"),
    (VaultUnavailableError("could not read secure storage: No recommended backend"),
     "Windows Credential Manager"),
    (ValueError("its time has passed"), "Its time has passed."),
    (LibraryError("notes.txt isn't a photo or video this app knows."), "notes.txt isn't a photo"),
    (RuntimeError("NoneType has no attribute 'id'"), UNEXPECTED),
    (KeyError("page_id"), UNEXPECTED),
])
def test_errors_in_plain_words(error, expected):
    text = plain_error(error)
    assert expected in text
    assert "NoneType" not in text and "backend" not in text and "Errno" not in text


def test_secrets_never_appear_in_messages():
    register_secret("s3cr3t-app-secret-value")
    assert "s3cr3t" not in plain_error(ValueError("bad secret s3cr3t-app-secret-value"))
    assert "EAAB" not in plain_error(ValueError("token EAABwzLixnjYBAOZBZC1234567890abcdefgh refused"))


def test_sentence():
    assert sentence("pick at least one weekday") == "Pick at least one weekday."
    assert sentence("Done!") == "Done!"
    assert sentence("clip.mp4: too long") == "clip.mp4: too long."
    assert sentence("") == ""


# the crash catcher -----------------------------------------------------------------------
def _raise(e):
    try:
        raise e
    except BaseException:
        return sys.exc_info()


def test_crash_is_logged_in_full_and_shown_in_plain_words(caplog):
    shown, now = [], [100.0]
    h = CrashHandler(shown.append, clock=lambda: now[0])
    with caplog.at_level(logging.ERROR, logger="itposts"):
        h.handle(*_raise(RuntimeError("NoneType has no attribute 'id'")))
    assert shown == [UNEXPECTED]
    assert "Traceback" in caplog.text and "NoneType has no attribute" in caplog.text
    h.handle(*_raise(PermissionError(13, "denied", "a.jpg")))        # 2 s later: logged, not shown
    now[0] += 2
    assert len(shown) == 1 and h.count == 2
    now[0] += 10
    h.handle(*_raise(PermissionError(13, "denied", "a.jpg")))
    assert len(shown) == 2 and "a.jpg" in shown[1]
    h.handle(*_raise(KeyboardInterrupt()))
    assert h.count == 3


def test_a_failing_message_never_crashes_the_handler(caplog):
    def broken(_text):
        raise RuntimeError("no screen")
    h = CrashHandler(broken)
    h.handle(*_raise(ValueError("x")))          # must not raise
    assert not h.showing


@pytest.mark.qt_no_exception_capture
def test_an_error_in_a_button_click_is_caught(qtbot, monkeypatch):
    shown = []
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)       # restored after the test
    import threading
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    install_crash_handler(shown.append)
    button = QPushButton("Boom")
    qtbot.addWidget(button)
    button.clicked.connect(lambda: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked")))
    button.click()
    assert shown and "busy" in shown[0]


def test_a_failed_start_says_so(monkeypatch, qtbot):
    shown = []
    def fail(app, argv):
        raise OSError(errno.ENOSPC, "full")
    monkeypatch.setattr(app_main, "_run", fail)
    monkeypatch.setattr(app_main, "show_problem", lambda text, title="": shown.append((title, text)))
    assert app_main.main(["itposts"]) == 1
    assert shown[0][0] == "Couldn't start" and "couldn't start. The disk is full" in shown[0][1]


# keyboard shortcuts ----------------------------------------------------------------------
def key(qtbot, widget, k, mods=Qt.KeyboardModifier.NoModifier):
    widget.setFocus()
    qtbot.keyClick(widget, k, mods)


def test_ctrl_number_goes_to_each_screen(window, qtbot):
    for n, (name, _) in enumerate(SCREENS, 1):
        key(qtbot, window.sidebar, getattr(Qt.Key, f"Key_{n}"), Qt.KeyboardModifier.ControlModifier)
        assert window.current() == name


def test_f1_ctrl_w_and_ctrl_q(window, qtbot):
    calls = []
    window.show_shortcuts = lambda: calls.append("help")
    key(qtbot, window.sidebar, Qt.Key.Key_F1)
    assert "help" in calls
    quits = []
    window.quit_requested.connect(lambda: quits.append(1))
    window.confirm = lambda title, text: False
    key(qtbot, window.sidebar, Qt.Key.Key_Q, Qt.KeyboardModifier.ControlModifier)
    assert quits == []
    window.confirm = lambda title, text: True
    key(qtbot, window.sidebar, Qt.Key.Key_Q, Qt.KeyboardModifier.ControlModifier)
    assert quits == [1]
    key(qtbot, window.sidebar, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
    assert not window.isVisible()


def test_library_shortcuts(window, store, qtbot):
    window.go("Library")
    lib = window.screens["Library"]
    asked = []
    lib.ask_text = lambda title, label, value="": asked.append(title) or "Motivation"
    key(qtbot, window.sidebar, Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier)
    assert asked == ["New queue"] and [n for _, n in store.list_queues()] == ["Motivation"]
    qid = store.list_queues()[0][0]
    a = store.add_item(ItemKind.TEXT, text="one", queue_id=qid)
    b = store.add_item(ItemKind.TEXT, text="two", queue_id=qid)
    lib.refresh()
    lib.items.setCurrentRow(1)
    key(qtbot, lib.items, Qt.Key.Key_Up, Qt.KeyboardModifier.ControlModifier)
    assert [i.id for i in store.list_items(qid)] == [b, a]
    edited = []
    lib.item_dialog = lambda kind, item=None: edited.append(item.id)
    key(qtbot, lib.items, Qt.Key.Key_Return)
    assert edited == [b]
    previewed = []
    lib.show_preview = lambda item, post_type: previewed.append(item.id)
    key(qtbot, lib.items, Qt.Key.Key_Space)
    assert previewed == [b]
    lib.ask = lambda title, text: True
    key(qtbot, lib.items, Qt.Key.Key_Delete)
    assert [i.id for i in store.list_items(qid)] == [a]
    assert "Ctrl+O" in lib.add_files_button.toolTip()


def test_delete_does_nothing_while_typing_elsewhere(window, store, qtbot):
    qid = store.add_queue("Q")
    store.add_item(ItemKind.TEXT, text="keep me", queue_id=qid)
    window.go("Library")
    lib = window.screens["Library"]
    lib.refresh()
    lib.items.setCurrentRow(0)
    lib.ask = lambda title, text: True
    key(qtbot, window.sidebar, Qt.Key.Key_Delete)
    assert len(store.list_items(qid)) == 1


def test_schedule_and_upcoming_shortcuts(window, store, qtbot):
    store.add_page("1", "P")
    store.add_queue("Q")
    window.go("Schedule")
    sched = window.screens["Schedule"]
    opened = []
    sched.slot_dialog = lambda slot=None: opened.append("slot")
    sched.fixed_dialog = lambda fixed=None: opened.append("fixed")
    key(qtbot, window.sidebar, Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier)
    key(qtbot, window.sidebar, Qt.Key.Key_N,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    assert opened == ["slot", "fixed"]
    store.add_slot(["mon"], "09:00", PostType.TEXT, store.list_queues()[0][0], [store.list_pages()[0].id])
    sched.refresh()
    sched.slots.selectRow(0)
    key(qtbot, sched.slots, Qt.Key.Key_Return)
    assert opened[-1] == "slot"
    asked = []
    sched.ask = lambda title, text: asked.append(title) or False
    key(qtbot, sched.slots, Qt.Key.Key_Delete)
    assert asked == ["Delete posting time"]
    window.go("Upcoming")
    up = window.screens["Upcoming"]
    undone = []
    up.undo = lambda: undone.append(1)
    up.undo_button.clicked.disconnect()
    up.undo_button.clicked.connect(up.undo)
    up.undo_button.setEnabled(True)
    key(qtbot, window.sidebar, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert undone == [1]


def test_screen_shortcuts_only_work_on_their_screen(window, store, qtbot):
    window.go("Home")
    window.screens["Library"].ask_text = lambda *a, **k: pytest.fail("Library's Ctrl+N on Home")
    window.screens["Pages"].reconnect = lambda: pytest.fail("Pages' Ctrl+N on Home")
    key(qtbot, window.sidebar, Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier)


def test_the_shortcut_list():
    html = shortcuts_html()
    assert all(keys in html for _, keys, _ in SHORTCUTS)
    assert "<b>Library</b>" in html and "Ctrl+Shift+T" in html


# empty screens and Tab order ----------------------------------------------------------------
def test_every_empty_list_says_what_to_do(window, qtbot):
    for name, _ in SCREENS:
        window.go(name)
        qtbot.wait(10)
        for view in window.screens[name].findChildren(QAbstractItemView):
            if (not view.isVisible() or isinstance(view, QHeaderView) or isinstance(view.parent(), QComboBox)
                    or view.model().rowCount()):
                continue
            assert empty_hint(view), f"{name}: an empty list with no hint"


def test_home_says_the_next_step(window, store):
    home = window.screens["Home"]
    home.refresh()
    assert "connect your Facebook Page" in home.coming_empty.text()
    store.add_page("1", "P")
    home.refresh()
    assert "make a queue in the Library" in home.coming_empty.text()
    store.add_queue("Q")
    home.refresh()
    assert "Schedule screen" in home.coming_empty.text()


def chain(window):
    order, w = [], window.sidebar.nextInFocusChain()
    while w is not window.sidebar and len(order) < 500:
        order.append(w)
        w = w.nextInFocusChain()
    return order


def test_tab_goes_from_each_list_to_its_buttons(window):
    order = chain(window)
    lib, sched, up = window.screens["Library"], window.screens["Schedule"], window.screens["Upcoming"]
    pairs = [(lib.queues, lib.new_queue_button), (lib.new_queue_button, lib.items),
             (lib.items, lib.up_button), (lib.delete_item_button, lib.add_files_button),
             (sched.slots, sched.add_slot_button), (sched.delete_slot_button, sched.fixed),
             (sched.fixed, sched.add_fixed_button), (up.plan, up.skip_button),
             (up.preview_button, up.recent)]
    for a, b in pairs:
        assert order.index(a) < order.index(b), (a.objectName() or a.text(), b.objectName() or b.text())


def test_ctrl_number_puts_the_keyboard_on_the_screen(window, qtbot):
    key(qtbot, window.sidebar, Qt.Key.Key_2, Qt.KeyboardModifier.ControlModifier)
    assert window.screens["Library"].isAncestorOf(window.focusWidget())


def test_a_hidden_window_leaves_the_database_alone(tmp_path, qtbot):
    s = open_db(tmp_path / "x.db")
    w = MainWindow(s, settings_file=tmp_path / "w.ini")
    qtbot.addWidget(w)
    s.close()
    w._minute.timeout.emit()              # the minute timer while the window is in the tray
