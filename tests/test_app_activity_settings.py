"""Activity (event log, filter, unread count) and Settings (branding, start with Windows, pop-ups)."""

import sys
from datetime import datetime, timedelta

import pytest

from itposts import paths, startup
from itposts.app.activity import ActivityScreen, unseen_count
from itposts.app.base import empty_hint
from itposts.app.settings_screen import SettingsScreen
from itposts.app.window import MainWindow
from itposts.db import open_db
from itposts.events import EventKind


@pytest.fixture
def store():
    s = open_db(paths.db_path())
    yield s
    s.close()


def events(store):
    now = datetime.now()
    store.add_event(now - timedelta(hours=3), EventKind.POSTED, "Posted the photo to Ahmad Hussain.")
    store.add_event(now - timedelta(hours=2), EventKind.QUEUE_EMPTY, "Skipped: the queue 'Clips' is empty.")
    store.add_event(now - timedelta(hours=1), EventKind.RETRYING, "Couldn't post yet; trying again at 10:05.")
    store.add_event(now, EventKind.RECONNECT, "Couldn't post to Ahmad Hussain: reconnect it.")


def rows(s):
    return [[s.list.topLevelItem(i).text(c) for c in range(3)] for i in range(s.list.topLevelItemCount())]


# ---------------------------------------------------------------- activity


def test_activity_lists_everything_newest_first_and_filters(store, qtbot):
    events(store)
    s = ActivityScreen(store)
    qtbot.addWidget(s)
    r = rows(s)
    assert [x[1] for x in r] == ["Reconnect a Page", "Trying again later", "Add more content", "Posted"]
    assert r[0][2] == "Couldn't post to Ahmad Hussain: reconnect it."
    assert s.list.topLevelItem(0).font(0).bold() and not s.list.topLevelItem(3).font(0).bold()
    assert "2 new thing(s) need you" in s.hint.text()

    s.filter.setCurrentText("Needs me")
    assert [x[1] for x in rows(s)] == ["Reconnect a Page", "Add more content"]
    s.filter.setCurrentText("Posts")
    assert [x[1] for x in rows(s)] == ["Posted"]
    s.filter.setCurrentText("Problems and retries")
    assert [x[1] for x in rows(s)] == ["Reconnect a Page", "Trying again later"]


def test_mark_all_seen(store, qtbot):
    events(store)
    s = ActivityScreen(store)
    qtbot.addWidget(s)
    assert unseen_count(store) == 2 and s.seen_button.isEnabled()
    with qtbot.waitSignal(s.seen_changed):
        s.seen_button.click()
    assert unseen_count(store) == 0 and not s.seen_button.isEnabled()
    assert not s.list.topLevelItem(0).font(0).bold() and s.hint.text() == ""


def test_empty_activity_and_log_folder(store, qtbot):
    s = ActivityScreen(store)
    qtbot.addWidget(s)
    assert empty_hint(s.list).startswith("Nothing has happened yet.") and s.hint.text() == ""
    s.filter.setCurrentText("Needs me")
    assert empty_hint(s.list) == "Nothing needs you right now."
    opened = []
    s.open_folder = opened.append
    s.log_button.click()
    assert opened == [paths.log_dir()]


def test_sidebar_badge(store, qtbot, tmp_path):
    w = MainWindow(store, settings_file=tmp_path / "w.ini")
    qtbot.addWidget(w)
    w.show()
    row = [w.sidebar.item(i).text() for i in range(w.sidebar.count())].index("Activity")
    events(store)
    w.update_badge()
    assert w.sidebar.item(row).text() == "Activity  (2)"
    w.screens["Activity"].mark_seen()               # through the signal
    assert w.sidebar.item(row).text() == "Activity"
    store.add_event(datetime.now(), EventKind.FAILED, "Gave up.")
    w._refresh_current()
    assert w.sidebar.item(row).text() == "Activity  (1)"
    w.screens["Home"].mark_seen()
    assert w.sidebar.item(row).text() == "Activity"


# ---------------------------------------------------------------- settings


def settings_screen(store, qtbot):
    s = SettingsScreen(store)
    qtbot.addWidget(s)
    opened = []
    s.open_folder = opened.append
    s.opened = opened
    s.show()
    qtbot.waitUntil(lambda: s.rendering == 0 and s.preview.pixmap() is not None
                    and not s.preview.pixmap().isNull(), timeout=20000)
    return s


def test_branding_is_saved_and_previewed(store, qtbot):
    s = settings_screen(store, qtbot)
    before = s.preview.pixmap().toImage()
    assert s.preview.pixmap().height() == 420
    s.monogram.setText("AH")
    s.name.setText("Ahmad Hussain")
    s.watermark.setText("Follow for daily motivation")
    saved = paths.Settings.load()
    assert (saved.brand_monogram, saved.brand_name, saved.brand_watermark) == (
        "AH", "Ahmad Hussain", "Follow for daily motivation")
    qtbot.waitUntil(lambda: s.rendering == 0 and s.preview.pixmap().toImage() != before, timeout=20000)
    assert s.brand().monogram == "AH"
    assert s.monogram.maxLength() == 3


def test_saving_keeps_other_settings(store, qtbot):
    old = paths.Settings.load()
    old.fb_app_id = "123456"
    old.save()
    s = settings_screen(store, qtbot)
    s.name.setText("X")
    s.notify_on_post.setChecked(True)
    saved = paths.Settings.load()
    assert saved.fb_app_id == "123456" and saved.notify_on_post and saved.brand_name == "X"


def test_folders_and_backgrounds_note(store, qtbot):
    s = settings_screen(store, qtbot)
    assert "Empty" in s.backgrounds_note.text()
    s.backgrounds_button.click()
    s.data_button.click()
    assert s.opened == [paths.backgrounds_dir(), paths.app_dir()]
    paths.backgrounds_dir().mkdir(parents=True, exist_ok=True)
    from media_factory import photo

    photo(paths.backgrounds_dir() / "a.jpg")
    s.refresh()
    assert s.backgrounds_note.text() == "1 photo(s) used behind quote cards."


@pytest.mark.skipif(sys.platform == "win32", reason="the real entry is tested on Windows below")
def test_start_with_windows_is_off_elsewhere(store, qtbot):
    s = settings_screen(store, qtbot)
    assert not s.start_with_windows.isEnabled() and "Only on Windows" in s.start_note.text()
    assert not startup.available() and startup.current() is None
    startup.set_enabled(True)                       # does nothing
    startup.sync(True)


def test_start_command():
    cmd = startup.command()
    assert cmd.endswith("-m itposts.app --background") and cmd.startswith('"')


@pytest.mark.skipif(sys.platform != "win32", reason="needs the Windows registry")
def test_start_with_windows_registry_entry(store, qtbot, monkeypatch):
    import winreg

    monkeypatch.setattr(startup, "VALUE_NAME", "IT Posts For You (test)")   # never the user's real entry
    try:
        s = settings_screen(store, qtbot)
        s.start_with_windows.setChecked(False)
        s.start_with_windows.setChecked(True)
        assert startup.current() == startup.command() and paths.Settings.load().start_with_windows
        s.start_with_windows.setChecked(False)
        assert startup.current() is None and not paths.Settings.load().start_with_windows
        startup.sync(True)
        assert startup.enabled()
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, startup.RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, startup.VALUE_NAME, 0, winreg.REG_SZ, "old path")
        startup.sync(True)                          # an old path is brought up to date
        assert startup.current() == startup.command()
        startup.sync(False)
        assert not startup.enabled()
    finally:
        startup.set_enabled(False)
