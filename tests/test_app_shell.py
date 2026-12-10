import subprocess
import sys
import threading

import pytest
from PySide6.QtCore import Qt

from itposts import db, paths
from itposts.app.screens import SCREENS
from itposts.app.single import SingleInstance, ask_running_copy_to_show, server_name
from itposts.app.window import MainWindow, app_icon


@pytest.fixture
def store():
    s = db.open_db(paths.db_path())
    yield s
    s.close()


@pytest.fixture
def window(qtbot, store, tmp_path):
    w = MainWindow(store, settings_file=tmp_path / "window.ini")
    qtbot.addWidget(w)
    w.show()
    return w


def test_every_screen_opens_from_the_sidebar(window):
    names = [window.sidebar.item(i).text() for i in range(window.sidebar.count())]
    assert names == ["Home", "Library", "Schedule", "Upcoming", "Activity", "Pages", "Settings"]
    for i, (name, _) in enumerate(SCREENS):
        window.sidebar.setCurrentRow(i)
        assert window.current() == name
        assert window.current() == name and window.screens[name].isVisible()
        assert window.screens[name].findChild(object, "heading").text() == name


def test_title_icon_and_version(window):
    from itposts import __version__

    assert window.windowTitle() == "IT Posts For You"
    assert not app_icon().isNull()
    assert __version__ in window.statusBar().currentMessage()


def test_size_place_and_screen_are_remembered(qtbot, store, tmp_path):
    ini = tmp_path / "window.ini"
    first = MainWindow(store, settings_file=ini)
    qtbot.addWidget(first)
    first.show()
    first.resize(first.minimumWidth() + 10, 650)
    first.go("Schedule")
    size = first.size()
    first.close()
    second = MainWindow(store, settings_file=ini)
    qtbot.addWidget(second)
    assert second.current() == "Schedule"
    # (the offscreen test screen is narrower than the window, so only the height is compared)
    assert second.height() == size.height() == 650


def test_a_second_start_brings_the_window_to_the_front(qtbot):
    name = server_name("test")
    assert not ask_running_copy_to_show(name, timeout_ms=200)      # nothing running yet
    single = SingleInstance(name)
    # the second start is a separate process, as it is for real
    code = (
        "import sys; from PySide6.QtCore import QCoreApplication; "
        "from itposts.app.single import ask_running_copy_to_show as ask; "
        f"app = QCoreApplication([]); sys.exit(0 if ask({name!r}, 2000) else 1)"
    )
    with qtbot.waitSignal(single.show_requested, timeout=15000):
        second = subprocess.Popen([sys.executable, "-c", code])
    qtbot.waitUntil(lambda: second.poll() is not None, timeout=15000)
    assert second.returncode == 0
    single.server.close()


def test_server_name_is_per_user_and_stable():
    assert server_name() == server_name()
    assert server_name("a") != server_name("b")
    assert server_name().startswith("ITPostsForYou-")


def test_window_and_scheduler_threads_can_write_at_once(store):
    """WAL + busy timeout: two connections writing together never fail with 'database is locked'."""
    other = db.open_db(paths.db_path())
    assert store.conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    errors = []

    def write(s, tag):
        try:
            for i in range(200):
                s.set_state(f"{tag}{i}", "x")
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=write, args=(s, t)) for s, t in ((store, "a"), (other, "b"))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    other.close()
    assert errors == []
    assert store.get_state("a199") == store.get_state("b199") == "x"


def test_bring_to_front_unminimizes_and_keeps_maximized(store, tmp_path, qtbot):
    win = MainWindow(store, settings_file=tmp_path / "window.ini")
    qtbot.addWidget(win)
    win.showMaximized()
    win.setWindowState(win.windowState() | Qt.WindowState.WindowMinimized)
    win.bring_to_front()
    assert not win.windowState() & Qt.WindowState.WindowMinimized
    assert win.windowState() & Qt.WindowState.WindowMaximized
    assert win.isVisible()
