"""The setup wizard, driven like a user would, against FakeGraph."""

import pytest
from fakegraph import FakeGraph
from test_facebook_connect import APP_ID, APP_SECRET, SHORT, happy_graph, one_page_of_accounts

from itposts import db, log, paths
from itposts.app.context import AppContext
from itposts.app.window import MainWindow
from itposts.app.wizard import CREATE, DETAILS, DONE, PICK, TOKEN, SetupWizard
from itposts.facebook.graph import GraphClient
from itposts.vault import Vault


class Env:
    def __init__(self, tmp_path, keyring, qtbot):
        self.db_path = tmp_path / "t.db"
        self.store = db.open_db(self.db_path)
        self.vault = Vault(keyring)
        self.fake: FakeGraph = happy_graph()
        self.ctx = AppContext(db_path=self.db_path, make_vault=lambda: self.vault,
                              make_graph=lambda: GraphClient(self.fake))
        self.qtbot = qtbot

    def wizard(self) -> SetupWizard:
        w = SetupWizard(self.store, self.ctx)
        self.qtbot.addWidget(w)
        w.show()
        return w

    def go_to_token(self, w, *, app_id=APP_ID, secret=APP_SECRET):
        w.next()                                   # welcome -> create app
        assert w.currentId() == CREATE
        w.next()
        assert w.currentId() == DETAILS
        details = w.page(DETAILS)
        details.app_id.setText(app_id)
        details.secret.setText(secret)
        w.next()
        assert w.currentId() == TOKEN

    def submit_token(self, w, token=SHORT):
        page = w.page(TOKEN)
        page.token.setText(token)
        w.next()                                   # starts the background call
        self.qtbot.waitUntil(lambda: not page.busy, timeout=5000)


@pytest.fixture
def env(tmp_path, memory_keyring, qtbot):
    e = Env(tmp_path, memory_keyring, qtbot)
    yield e
    e.store.close()


def test_happy_path_connects_the_chosen_page_and_checks_it(env, qtbot):
    logger = log.setup_logging(paths.log_dir())
    w = env.wizard()
    env.go_to_token(w)
    env.submit_token(w)
    assert w.currentId() == PICK
    pick = w.page(PICK)
    assert [p.name for _, p in pick.boxes] == ["Daily Motivation", "Cooking Tips"]
    pick.boxes[1][0].setChecked(False)             # only the first
    w.next()
    assert w.currentId() == DONE
    qtbot.waitUntil(lambda: not w.page(DONE).checking, timeout=5000)
    assert "working" in w.page(DONE).result.text()

    assert [p.name for p in env.store.list_pages()] == ["Daily Motivation"]
    assert env.vault.get_app_secret() == APP_SECRET
    assert env.vault.get_page_token("1001").startswith("EAAJpageTokenOne")
    assert env.vault.get_page_token("1002") is None
    assert paths.Settings.load().fb_app_id == APP_ID
    assert w.connected == ["Daily Motivation"]
    exchange = next(c for c in env.fake.calls if c["path"] == "oauth/access_token")
    assert exchange["params"]["fb_exchange_token"] == SHORT

    w.accept()                                     # Finish: nothing secret stays in the window
    assert w.page(DETAILS).secret.text() == "" and w.page(TOKEN).token.text() == ""
    logger.error("debug dump: %s %s", APP_SECRET, SHORT)    # even if something logged them
    for h in logger.handlers:
        h.flush()
        h.close()
    text = (paths.log_dir() / "itposts.log").read_text(encoding="utf-8")
    assert "setup wizard connected Daily Motivation" in text
    assert APP_SECRET not in text and SHORT not in text


def test_a_wrong_secret_is_explained_and_the_wizard_stays(env):
    env.fake.routes[("GET", "oauth/access_token")] = [(400, "error_bad_secret.json")]
    w = env.wizard()
    env.go_to_token(w)
    env.submit_token(w)
    assert w.currentId() == TOKEN
    status = w.page(TOKEN).status.text()
    assert "didn't accept these details" in status
    assert APP_SECRET not in status and SHORT not in status
    assert env.store.list_pages() == [] and env.vault.get_app_secret() is None
    # fixed on Facebook's side: trying again works
    env.fake.routes[("GET", "oauth/access_token")] = ["oauth_access_token.json"]
    env.submit_token(w)
    assert w.currentId() == PICK


def test_no_pages_ticked_on_facebook(env):
    env.fake.routes[("GET", "me/accounts")] = [{"data": []}]
    w = env.wizard()
    env.go_to_token(w)
    env.submit_token(w)
    assert w.currentId() == TOKEN
    assert "No Pages found" in w.page(TOKEN).status.text()


def test_a_page_where_you_cannot_post_cannot_be_ticked(env):
    accounts = one_page_of_accounts()
    accounts["data"][1]["tasks"] = ["ANALYZE"]
    env.fake.routes[("GET", "me/accounts")] = [accounts]
    w = env.wizard()
    env.go_to_token(w)
    env.submit_token(w)
    cb, page = w.page(PICK).boxes[1]
    assert not cb.isEnabled() and not cb.isChecked() and "can't post" in cb.text()


def test_fields_are_checked_before_next(env, qtbot):
    w = env.wizard()
    w.next()
    w.next()
    details = w.page(DETAILS)
    details.app_id.setText("my-app")
    details.secret.setText(APP_SECRET)
    assert not details.isComplete() and "number" in details.hint.text()
    details.app_id.setText(APP_ID)
    details.secret.setText("not-a-secret")
    assert not details.isComplete() and "32 letters" in details.hint.text()
    details.secret.setText(f"  {APP_SECRET}\n")    # stray spaces from copying are fine
    assert details.isComplete() and "received (32 characters)" in details.hint.text()
    assert details.secret.echoMode() == details.secret.EchoMode.Password
    w.next()
    token = w.page(TOKEN)
    token.token.setText("hello")
    assert not token.isComplete() and "EAA" in token.status.text()


def test_reconnecting_skips_app_creation_and_reuses_the_saved_secret(env):
    paths.Settings(fb_app_id=APP_ID).save()
    env.vault.set_app_secret(APP_SECRET)
    log.register_secret(APP_SECRET)
    w = env.wizard()
    assert w.page(0).have_app.isChecked()
    w.next()
    assert w.currentId() == DETAILS                # skipped "create your app"
    details = w.page(DETAILS)
    assert details.app_id.text() == APP_ID and details.secret.text() == ""
    assert details.isComplete() and "saved App Secret" in details.hint.text()
    w.next()
    env.submit_token(w)
    assert w.currentId() == PICK
    exchange = next(c for c in env.fake.calls if c["path"] == "oauth/access_token")
    assert exchange["params"]["client_secret"] == APP_SECRET


def test_add_pages_on_the_pages_screen_opens_the_wizard(env, tmp_path, qtbot):
    win = MainWindow(env.store, settings_file=tmp_path / "w.ini", ctx=env.ctx)
    qtbot.addWidget(win)
    win.show()
    win.screens["Pages"].add_button.click()
    assert win.wizard is not None and win.wizard.isVisible()
    win.screens["Pages"].add_button.click()        # a second click doesn't open another one
    wizard = win.wizard
    wizard.reject()
    qtbot.waitUntil(lambda: win.wizard is None, timeout=2000)
    assert not wizard.isVisible()
