"""Pages screen: health checks in the background (FakeGraph), on/off, remove, reconnect."""

from datetime import UTC, datetime, timedelta

import pytest
from fakegraph import FakeGraph
from test_facebook_connect import APP_ID, connected, debug_with, happy_graph

from itposts import db, paths
from itposts.app.context import AppContext
from itposts.app.health import OK, HealthRecord, load_health, save_health
from itposts.app.pages import PagesScreen
from itposts.db import ItemKind, PostType
from itposts.facebook.graph import GraphClient
from itposts.vault import Vault


class Env:
    def __init__(self, tmp_path, keyring, qtbot):
        self.db_path = tmp_path / "t.db"
        self.store = db.open_db(self.db_path)
        self.vault = Vault(keyring)
        self.fake: FakeGraph = happy_graph()
        self.ctx = AppContext(db_path=self.db_path, make_vault=lambda: self.vault,
                              make_graph=lambda: GraphClient(self.fake),
                              load_settings=lambda: paths.Settings(fb_app_id=APP_ID))
        self.qtbot = qtbot
        self.asked: list[str] = []
        self.told: list[str] = []
        self.answer = True

    def connect_page(self):
        connected(self.store, self.vault)          # "Daily Motivation" (1001)
        return self.store.list_pages()[0]

    def screen(self, show=True) -> PagesScreen:
        s = PagesScreen(self.store, self.ctx)
        self.qtbot.addWidget(s)
        s.ask = lambda title, text: (self.asked.append(text), self.answer)[1]
        s.tell = lambda title, text: self.told.append(text)
        if show:
            s.show()
        return s

    def checked(self, s: PagesScreen):
        self.qtbot.waitUntil(lambda: not s.checking, timeout=5000)

    def calls(self, path):
        return [c for c in self.fake.calls if c["path"] == path]


@pytest.fixture
def env(tmp_path, memory_keyring, qtbot):
    e = Env(tmp_path, memory_keyring, qtbot)
    yield e
    e.store.close()


def card_of(s, page):
    return s.cards[page.id]


def test_no_pages_yet(env):
    s = env.screen()
    assert not s.empty.isHidden()
    assert not s.check_button.isEnabled()
    assert env.fake.calls == []


def test_a_working_page_is_checked_when_the_screen_opens(env):
    page = env.connect_page()
    s = env.screen()
    assert s.checking                              # runs in the background
    env.checked(s)
    card = card_of(s, page)
    assert "Working" in card.status.text() and "Not" not in card.status.text()
    assert card.property("health") == "ok"
    assert card.notes.isHidden()
    assert "Last checked" in s.checked_label.text()
    assert load_health(env.store, page.id).state == OK


@pytest.mark.parametrize(
    ("debug", "expect"),
    [
        (debug_with(expires_at=int(datetime(2020, 1, 1, tzinfo=UTC).timestamp())), "expires on 2020-01-01"),
        (debug_with(app_id="42"), "different Facebook app"),
        (debug_with(is_valid=False, error={"message": "Session expired"}), "no longer valid"),
    ],
    ids=["expired", "wrong app", "invalid"],
)
def test_a_broken_connection_is_explained(env, debug, expect):
    page = env.connect_page()
    env.fake.routes[("GET", "debug_token")] = [debug]
    s = env.screen()
    env.checked(s)
    card = card_of(s, page)
    assert "Not working" in card.status.text()
    assert card.property("health") == "problem"
    assert expect in card.notes.text() and not card.notes.isHidden()
    assert "Reconnect" in card.notes.text()


def test_facebook_refusing_the_token_is_a_problem(env):
    page = env.connect_page()
    env.fake.routes[("GET", "1001")] = [(400, "error_token_expired.json")]
    s = env.screen()
    env.checked(s)
    assert "Pages screen" in card_of(s, page).notes.text()


def test_a_recent_result_is_shown_without_asking_facebook_again(env):
    page = env.connect_page()
    save_health(env.store, page.id, HealthRecord(OK, datetime.now() - timedelta(minutes=10)))
    s = env.screen()
    assert not s.checking and env.calls("debug_token") == []
    assert "Working" in card_of(s, page).status.text()
    s.check_button.click()                         # "Check again" always asks
    env.checked(s)
    assert len(env.calls("debug_token")) == 1


def test_a_failed_check_is_reported(env):
    env.connect_page()
    env.ctx.make_graph = lambda: (_ for _ in ()).throw(RuntimeError("no network adapter"))
    s = env.screen()
    env.checked(s)
    assert "didn't finish" in s.checked_label.text()
    assert s.check_button.isEnabled()


def test_switching_a_page_off_and_on(env):
    page = env.connect_page()
    save_health(env.store, page.id, HealthRecord(OK, datetime.now()))
    s = env.screen()
    card_of(s, page).enabled_box.setChecked(False)
    assert env.store.list_pages(enabled_only=True) == []
    assert "Switched off" in " ".join(w.text() for w in card_of(s, page).findChildren(type(s.empty)))
    card_of(s, page).enabled_box.setChecked(True)
    assert len(env.store.list_pages(enabled_only=True)) == 1


def test_removing_a_page_keeps_history_and_switches_off_its_own_slots(env):
    page = env.connect_page()
    other = env.store.add_page("2002", "Other Page")
    q = env.store.add_queue("Q")
    item = env.store.add_item(ItemKind.TEXT, text="hi", queue_id=q)
    only_this = env.store.add_slot(["mon"], "09:00", PostType.TEXT, q, [page.id], "Only this")
    shared = env.store.add_slot(["tue"], "09:00", PostType.TEXT, q, [page.id, other], "Shared")
    fixed = env.store.add_fixed_post(item, PostType.TEXT, datetime.now() + timedelta(days=1), [page.id])
    env.store.record("slot:1@x", page.id, PostType.TEXT, "posted", fb_post_id="1001_5")
    save_health(env.store, page.id, HealthRecord(OK, datetime.now()))
    s = env.screen()

    env.answer = False
    card_of(s, page).remove_button.click()
    assert len(env.store.list_pages()) == 2         # said no: nothing changed
    assert "1 weekly posting time" in env.asked[0] and "1 one-off post" in env.asked[0]

    env.answer = True
    card_of(s, page).remove_button.click()
    assert [p.name for p in env.store.list_pages()] == ["Other Page"]
    assert env.vault.get_page_token("1001") is None
    slots = {sl.id: sl for sl in env.store.list_slots()}
    assert not slots[only_this].enabled
    assert slots[shared].enabled and slots[shared].page_ids == [other]
    assert env.store.list_fixed_posts("cancelled")[0].id == fixed
    history = env.store.conn.execute("SELECT * FROM history").fetchall()
    assert len(history) == 1 and history[0]["fb_post_id"] == "1001_5"
    assert env.store.get_state(f"health:{page.id}") is None
    assert page.id not in s.cards


def test_reconnect_and_add_open_the_setup_wizard(env, qtbot):
    page = env.connect_page()
    save_health(env.store, page.id, HealthRecord(OK, datetime.now()))
    s = env.screen()
    with qtbot.waitSignal(s.wizard_requested):
        card_of(s, page).reconnect_button.click()
    with qtbot.waitSignal(s.wizard_requested):
        s.add_button.click()
