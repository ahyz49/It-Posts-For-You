"""Settings → Invite a friend, and the invite dialog."""

import pytest
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QLineEdit

from itposts import db, invite, log, paths
from itposts.app.context import AppContext
from itposts.app.invite_dialog import InviteDialog
from itposts.app.settings_screen import SettingsScreen
from itposts.vault import Vault

APP_ID = "1234567890123"
SECRET = "0123456789abcdef0123456789abcdef"


@pytest.fixture
def store(tmp_path):
    s = db.open_db(tmp_path / "t.db")
    yield s
    s.close()


def screen(store, qtbot, vault):
    s = SettingsScreen(store, AppContext(make_vault=lambda: vault))
    qtbot.addWidget(s)
    s.shown = []
    s.show_invite = lambda *a: s.shown.append(a)
    s.told = []
    s.tell = lambda title, text: s.told.append(text)
    return s


def connect(store, app_id=APP_ID, **extra):
    paths.app_dir()
    paths.Settings(fb_app_id=app_id, brand_name="Ahmad", **extra).save()
    store.add_page("1001", "My Page")


def test_disabled_until_a_page_is_connected(store, qtbot, memory_keyring):
    s = screen(store, qtbot, Vault(memory_keyring))
    assert not s.invite_button.isEnabled()
    assert "Connect your Page first" in s.invite_note.text()


def test_makes_the_code_from_the_saved_secret(store, qtbot, memory_keyring):
    vault = Vault(memory_keyring)
    vault.set_app_secret(SECRET)
    connect(store)
    s = screen(store, qtbot, vault)
    assert s.invite_button.isEnabled()
    s.invite_button.click()
    assert s.shown == [(APP_ID, SECRET, "Ahmad")]


def test_no_saved_secret_says_what_to_do(store, qtbot, memory_keyring):
    connect(store)
    s = screen(store, qtbot, Vault(memory_keyring))
    s.invite_button.click()
    assert not s.shown and "Reconnect" in s.told[0]


def test_invited_friends_cannot_pass_it_on(store, qtbot, memory_keyring):
    vault = Vault(memory_keyring)
    vault.set_app_secret(SECRET)
    connect(store, invited_by="Ahmad")
    s = screen(store, qtbot, vault)
    assert not s.invite_button.isEnabled()
    assert "Ahmad's Facebook app" in s.invite_note.text()
    s.invite_friend()
    assert not s.shown


def test_dialog_code_hidden_copy_and_cleared(qtbot, tmp_path):
    logger = log.setup_logging(paths.log_dir())
    d = InviteDialog(APP_ID, SECRET, "Ahmad")
    qtbot.addWidget(d)
    assert d.code.echoMode() == QLineEdit.EchoMode.Password
    got = invite.read(d.code.text())
    assert (got.secret, got.from_name) == (SECRET, "Ahmad")
    d.name.setText("Ahmad H")
    assert invite.read(d.code.text()).from_name == "Ahmad H"
    d.show_button.click()
    assert d.code.echoMode() == QLineEdit.EchoMode.Normal
    d.copy()
    clip = QGuiApplication.clipboard()
    assert clip.text() == d.code.text()
    d.clear_clipboard()                       # what the 2-minute timer does
    assert clip.text() == ""
    assert "cleared" in d.note.text()
    d.copy()
    clip.setText("something else the user copied")
    d.clear_clipboard()                       # never wipes what isn't ours
    assert clip.text() == "something else the user copied"
    d.copy()
    d.reject()                                # closing early clears it too
    assert clip.text() == ""
    for h in logger.handlers:
        h.flush()
    text = (paths.log_dir() / "itposts.log").read_text(encoding="utf-8")
    assert "invite code copied" in text and SECRET not in text and d.code.text() not in text
    logger.handlers.clear()


def test_save_a_problem_report(store, qtbot, memory_keyring, tmp_path):
    import zipfile

    vault = Vault(memory_keyring)
    vault.set_app_secret(SECRET)
    connect(store)
    s = screen(store, qtbot, vault)
    s.report_folder = lambda: tmp_path / "Desktop"
    s.opened = []
    s.open_folder = s.opened.append
    s.report_button.click()
    [made] = list((tmp_path / "Desktop").glob("IT-Posts-problem-report-*.zip"))
    assert s.opened == [made.parent]
    assert made.name in s.told[0] and "no passwords" in s.told[0]
    with zipfile.ZipFile(made) as z:
        assert "My Page" in z.read("summary.txt").decode()


def test_problem_report_failure_is_explained(store, qtbot, memory_keyring, tmp_path):
    s = screen(store, qtbot, Vault(memory_keyring))
    blocker = tmp_path / "Desktop"
    blocker.write_text("a file where the folder should be")
    s.report_folder = lambda: blocker
    s.report_button.click()
    assert s.told and s.told[0].startswith("Couldn't save the report.")
