from datetime import UTC, datetime
from pathlib import Path

import pytest
from fakegraph import FakeGraph

from itposts import db, log, paths
from itposts.facebook import connect as fc
from itposts.facebook.graph import GRAPH_VERSION, GraphClient, GraphError
from itposts.vault import Vault

APP_ID = "123456789012345"
APP_SECRET = "0123456789abcdef0123456789abcdef"
SHORT = "EAAJshortLivedUserToken00000000000000000000XX"
LONG = "EAAJlongLivedUserToken000000000000000000000ZZ"
PAGE1_TOKEN = "EAAJpageTokenOne000000000000000000000000AA"
NOW = datetime(2026, 12, 9, tzinfo=UTC)


@pytest.fixture
def store(tmp_path):
    s = db.open_db(tmp_path / "t.db")
    yield s
    s.close()


@pytest.fixture
def vault(memory_keyring):
    return Vault(memory_keyring)


def one_page_of_accounts() -> dict:
    """me_accounts_1.json without its "next" link: a complete list of two Pages."""
    import json

    from fakegraph import fixture
    data = json.loads(fixture("me_accounts_1.json"))
    del data["paging"]["next"]
    return data


def happy_graph() -> FakeGraph:
    return (
        FakeGraph()
        .on("GET", "oauth/access_token", "oauth_access_token.json")
        .on("GET", "me/accounts", one_page_of_accounts())
        .on("GET", "debug_token", "debug_token_page.json")
        .on("GET", "1001", "page_1001.json")
    )


def add_page_two(fake: FakeGraph) -> FakeGraph:
    # the "next" link of page 1 of me/accounts is absolute; it routes to the same path
    fake.routes[("GET", "me/accounts")] = ["me_accounts_1.json", "me_accounts_2.json"]
    return fake


# ----------------------------------------------------------------- graph client
def test_client_uses_current_version_and_user_agent():
    fake = FakeGraph().on("GET", "1001", "page_1001.json")
    GraphClient(fake).get("1001", fields="id,name")
    call = fake.calls[0]
    assert GRAPH_VERSION == "v26.0"
    assert call["params"] == {"fields": "id,name"}
    assert call["headers"]["User-Agent"].startswith("ITPostsForYou/")


def test_client_parses_errors():
    fake = FakeGraph().on("GET", "1001", (400, "error_token_expired.json"))
    with pytest.raises(GraphError) as exc:
        GraphClient(fake).get("1001")
    e = exc.value
    assert (e.code, e.subcode, e.http_status) == (190, 463, 400)
    assert e.is_auth_error and not e.is_transient
    assert "Reconnect" in e.friendly()


def test_rate_limit_and_server_errors_are_transient():
    fake = FakeGraph().on("GET", "a", (400, "error_rate_limit.json")).on("GET", "b", (503, {}))
    for path in ("a", "b"):
        with pytest.raises(GraphError) as exc:
            GraphClient(fake).get(path)
        assert exc.value.is_transient
    assert exc.value.http_status == 503


def test_non_json_reply_is_an_error():
    def transport(*_):
        return 502, b"<html>Bad gateway</html>"

    with pytest.raises(GraphError, match="unexpected reply"):
        GraphClient(transport).get("x")


def test_network_failure_is_friendly(monkeypatch):
    import urllib.error
    import urllib.request

    def boom(*a, **k):
        raise urllib.error.URLError("no route to host")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    with pytest.raises(GraphError) as exc:
        GraphClient().get("me")
    assert exc.value.type == "network" and exc.value.is_transient
    assert "internet" in exc.value.friendly()


def test_post_sends_form_body_and_files(tmp_path):
    fake = FakeGraph().on("POST", "1001/feed", {"id": "1001_1"})
    GraphClient(fake).post("1001/feed", message="hi", published=True, access_token=PAGE1_TOKEN)
    call = fake.calls[0]
    assert call["form"] == {"message": "hi", "published": "true", "access_token": PAGE1_TOKEN}
    assert call["params"] == {}  # the token is in the body, not the URL

    img = tmp_path / "a.jpg"
    img.write_bytes(b"\xff\xd8jpegdata")
    fake.on("POST", "1001/photos", {"id": "9"})
    GraphClient(fake).post("1001/photos", files={"source": img}, access_token=PAGE1_TOKEN)
    body = fake.calls[-1]["body"]
    assert b'filename="a.jpg"' in body and b"\xff\xd8jpegdata" in body
    assert fake.calls[-1]["headers"]["Content-Type"].startswith("multipart/form-data; boundary=")


def test_get_all_follows_paging():
    fake = add_page_two(FakeGraph())
    rows = GraphClient(fake).get_all("me/accounts")
    assert [r["id"] for r in rows] == ["1001", "1002", "1003"]
    assert fake.calls[1]["params"]["after"] == "QVFJ"


# ----------------------------------------------------------------- connecting
def test_exchange_token_sends_the_right_request():
    fake = happy_graph()
    assert fc.exchange_token(GraphClient(fake), f" {APP_ID} ", APP_SECRET, SHORT + "\n") == LONG
    p = fake.calls[0]["params"]
    assert p == {"grant_type": "fb_exchange_token", "client_id": APP_ID,
                 "client_secret": APP_SECRET, "fb_exchange_token": SHORT}


def test_exchange_token_explains_bad_details():
    fake = FakeGraph().on("GET", "oauth/access_token", (400, "error_bad_secret.json"))
    with pytest.raises(fc.ConnectError, match="same app"):
        fc.exchange_token(GraphClient(fake), APP_ID, "wrong", SHORT)
    with pytest.raises(fc.ConnectError, match="App ID should be a number"):
        fc.exchange_token(GraphClient(fake), "my-app", APP_SECRET, SHORT)


def test_list_pages_reads_all_pages_and_roles():
    pages = fc.list_pages(GraphClient(add_page_two(FakeGraph())), LONG)
    assert [(p.name, p.can_publish) for p in pages] == [
        ("Daily Motivation", True), ("Cooking Tips", True), ("Analytics Only", False)]
    assert PAGE1_TOKEN not in repr(pages[0])  # tokens never show up in printouts


def test_list_pages_none_found():
    fake = FakeGraph().on("GET", "me/accounts", {"data": []})
    with pytest.raises(fc.ConnectError, match="No Pages found"):
        fc.list_pages(GraphClient(fake), LONG)


def test_connect_saves_pages_and_tokens(store, vault):
    fake = happy_graph()
    chosen = fc.connect(GraphClient(fake), store, vault, APP_ID, APP_SECRET, SHORT,
                        choose=lambda pages: pages[:1])
    assert [p.id for p in chosen] == ["1001"]
    assert [(p.fb_page_id, p.name) for p in store.list_pages()] == [("1001", "Daily Motivation")]
    assert vault.get_page_token("1001") == PAGE1_TOKEN
    assert vault.get_app_secret() == APP_SECRET


def test_connect_refuses_pages_without_publish_role(store, vault):
    fake = add_page_two(happy_graph())
    with pytest.raises(fc.ConnectError, match="Analytics Only"):
        fc.connect(GraphClient(fake), store, vault, APP_ID, APP_SECRET, SHORT,
                   choose=lambda pages: [p for p in pages if p.id == "1003"])
    assert store.list_pages() == []


def test_reconnecting_updates_instead_of_duplicating(store, vault):
    for _ in range(2):
        fc.connect(GraphClient(happy_graph()), store, vault, APP_ID, APP_SECRET, SHORT)
    assert len(store.list_pages()) == 2


def test_tokens_from_connecting_are_hidden_in_the_log(store, vault, memory_keyring):
    logger = log.setup_logging(paths.log_dir())
    fc.connect(GraphClient(happy_graph()), store, vault, APP_ID, APP_SECRET, SHORT)
    logger.error("debug dump: %s %s %s %s", SHORT, LONG, PAGE1_TOKEN, APP_SECRET)
    for h in logger.handlers:
        h.flush()
        h.close()
    text = Path(paths.log_dir() / "itposts.log").read_text(encoding="utf-8")
    assert "connected page Daily Motivation (1001)" in text
    for s in (SHORT, LONG, PAGE1_TOKEN, APP_SECRET):
        assert s not in text


# ----------------------------------------------------------------- health check
def connected(store, vault):
    fc.connect(GraphClient(happy_graph()), store, vault, APP_ID, APP_SECRET, SHORT,
               choose=lambda pages: pages[:1])


def test_health_ok(store, vault):
    connected(store, vault)
    fake = happy_graph()
    (h,) = fc.check_pages(GraphClient(fake), store, vault, APP_ID, now=NOW)
    assert h.ok and h.problems == [] and h.warnings == []
    debug = next(c for c in fake.calls if c["path"] == "debug_token")
    assert debug["params"]["input_token"] == PAGE1_TOKEN


def test_health_missing_token(store, vault):
    store.add_page("1001", "Daily Motivation")
    (h,) = fc.check_pages(GraphClient(FakeGraph()), store, vault, APP_ID, now=NOW)
    assert not h.ok and "Reconnect" in h.problems[0]


def test_health_invalid_token(store, vault):
    connected(store, vault)
    fake = happy_graph().on("GET", "debug_token", "debug_token_invalid.json")
    fake.routes[("GET", "debug_token")] = ["debug_token_invalid.json"]
    (h,) = fc.check_pages(GraphClient(fake), store, vault, APP_ID, now=NOW)
    assert not h.ok and "changed their password" in h.problems[0]
    assert not any(c["path"] == "1001" for c in fake.calls)  # no point testing a dead token


def debug_with(**changes) -> dict:
    import json

    from fakegraph import fixture
    data = json.loads(fixture("debug_token_page.json"))
    data["data"].update(changes)
    return data


@pytest.mark.parametrize(
    ("changes", "expect"),
    [
        ({"scopes": ["pages_show_list"]}, "pages_manage_posts, pages_read_engagement"),
        ({"type": "USER"}, "not a Page token"),
        ({"profile_id": "9999"}, "different Page"),
        ({"app_id": "42"}, "different Facebook app"),
        ({"expires_at": int(datetime(2026, 12, 1, tzinfo=UTC).timestamp())}, "expires on 2026-12-01"),
    ],
)
def test_health_problems(store, vault, changes, expect):
    connected(store, vault)
    fake = happy_graph()
    fake.routes[("GET", "debug_token")] = [debug_with(**changes)]
    (h,) = fc.check_pages(GraphClient(fake), store, vault, APP_ID, now=NOW)
    assert not h.ok
    assert any(expect in p for p in h.problems), h.problems


def test_health_warnings_do_not_block_posting(store, vault):
    connected(store, vault)
    soon = int(datetime(2026, 12, 15, tzinfo=UTC).timestamp())
    later = int(datetime(2027, 3, 1, tzinfo=UTC).timestamp())
    fake = happy_graph()
    fake.routes[("GET", "debug_token")] = [debug_with(expires_at=later, data_access_expires_at=soon)]
    (h,) = fc.check_pages(GraphClient(fake), store, vault, APP_ID, now=NOW)
    assert h.ok
    assert any("2027-03-01" in w for w in h.warnings)
    assert any("re-confirm access by 2026-12-15" in w for w in h.warnings)


def test_health_rejected_page_call_and_network_trouble(store, vault):
    connected(store, vault)
    fake = happy_graph()
    fake.routes[("GET", "1001")] = [(400, "error_token_expired.json")]
    (h,) = fc.check_pages(GraphClient(fake), store, vault, APP_ID, now=NOW)
    assert not h.ok

    fake.routes[("GET", "1001")] = [(503, {})]
    (h,) = fc.check_pages(GraphClient(fake), store, vault, APP_ID, now=NOW)
    assert h.ok and h.warnings  # Facebook being down is not the connection's fault


def test_health_picks_up_page_rename(store, vault):
    connected(store, vault)
    fake = happy_graph()
    fake.routes[("GET", "1001")] = [{"id": "1001", "name": "Daily Motivation Official"}]
    fc.check_pages(GraphClient(fake), store, vault, APP_ID, now=NOW)
    assert store.list_pages()[0].name == "Daily Motivation Official"


def test_health_without_app_secret_still_checks_page(store, vault):
    connected(store, vault)
    vault.delete_app_secret()
    (h,) = fc.check_pages(GraphClient(happy_graph()), store, vault, APP_ID, now=NOW)
    assert h.ok and "basic check" in h.warnings[0]
