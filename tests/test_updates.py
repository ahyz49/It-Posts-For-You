"""The update checker: versions, GitHub's answers, once a day, one pop-up per version. No network."""

import io
import json
import urllib.error
from datetime import datetime, timedelta

import pytest

from itposts import __version__, paths, updates
from itposts.app.updater import UpdateWatcher
from itposts.db import open_db
from itposts.updates import Release, UpdateError, is_newer, version_tuple

NOW = datetime(2026, 12, 10, 9, 0)


def answer(tag, assets=()):
    body = {"tag_name": tag, "html_url": f"https://github.com/ahyz49/It-Posts-For-You/releases/tag/{tag}",
            "assets": [{"name": n, "browser_download_url": f"https://github.com/ahyz49/It-Posts-For-You/"
                                                           f"releases/download/{tag}/{n}"} for n in assets]}
    return lambda url: json.dumps(body).encode()


def failing(error):
    def fetch(url):
        raise error
    return fetch


def page(tag):
    """The releases page's "latest" link, redirecting to ``tag``."""
    return lambda url: f"https://github.com/ahyz49/It-Posts-For-You/releases/tag/{tag}"


def no_page(url):
    raise urllib.error.URLError("no network")


def bump(version, by=1):
    parts = list(version_tuple(version))
    parts[1] += by
    return ".".join(map(str, parts))


@pytest.fixture
def store(tmp_path):
    s = open_db(tmp_path / "u.db")
    yield s
    s.close()


def test_versions():
    assert version_tuple("v0.20.0") == (0, 20, 0) and version_tuple("1.2") == (1, 2)
    assert is_newer("0.20.0", "0.19.9") and is_newer("v1.0", "0.99.0") and is_newer("0.20.1", "0.20")
    assert not is_newer("0.20.0", "0.20.0") and not is_newer("0.9.0", "0.10.0")
    assert not is_newer("nightly", "0.1.0")


def test_latest_prefers_the_setup_file():
    r = updates.latest(answer("v9.0.0", ["THIRD-PARTY-NOTICES.txt", "ITPostsForYou-Setup-9.0.0.exe"]))
    assert r == Release("9.0.0", "https://github.com/ahyz49/It-Posts-For-You/releases/download/v9.0.0/"
                                 "ITPostsForYou-Setup-9.0.0.exe")
    assert r.newer
    assert updates.latest(answer("v9.0.0")).url.endswith("/releases/tag/v9.0.0")


@pytest.mark.parametrize("fetch, says", [
    (failing(urllib.error.URLError("no network")), "Couldn't reach GitHub"),
    (failing(urllib.error.HTTPError("u", 503, "busy", {}, io.BytesIO())), "GitHub answered 503"),
    (lambda url: b"<html>", "doesn't understand"),
    (lambda url: b'{"message": "rate limited"}', "doesn't understand"),
    (answer("latest-and-greatest"), "unusual name"),
])
def test_problems_are_explained(fetch, says):
    with pytest.raises(UpdateError, match="Couldn't reach GitHub"):   # the page fallback's own error
        updates.latest(fetch, no_page)
    with pytest.raises(UpdateError):
        updates.latest(fetch, lambda url: "https://github.com/somewhere/else")


def test_no_release_yet():
    assert updates.latest(failing(urllib.error.HTTPError("u", 404, "nf", {}, io.BytesIO())), no_page) is None
    assert updates.latest(failing(urllib.error.HTTPError("u", 403, "rl", {}, io.BytesIO())),
                          lambda url: "https://github.com/ahyz49/It-Posts-For-You/releases") is None


@pytest.mark.parametrize("api", [
    failing(urllib.error.HTTPError("u", 403, "rate limit exceeded", {}, io.BytesIO())),
    failing(urllib.error.HTTPError("u", 429, "too many", {}, io.BytesIO())),
    lambda url: b'{"message": "API rate limit exceeded"}',
])
def test_a_refusing_api_falls_back_to_the_releases_page(api):
    r = updates.latest(api, page("v9.1.0"))
    assert r == Release("9.1.0", "https://github.com/ahyz49/It-Posts-For-You/releases/tag/v9.1.0")
    with pytest.raises(UpdateError, match="GitHub answered 403"):
        updates.latest(api, failing(urllib.error.HTTPError("u", 403, "x", {}, io.BytesIO())))


def test_the_page_is_not_asked_when_the_api_answers():
    def must_not(url):
        raise AssertionError("asked the page")
    assert updates.latest(answer("v9.0.0"), must_not).version == "9.0.0"


def test_resolve_reads_the_redirect_without_following_it():
    import http.server
    import threading

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_HEAD(self):  # noqa: N802
            if self.path == "/latest":
                self.send_response(302)
                self.send_header("Location", "/tag/v1.2.3")
            else:
                self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        assert updates._resolve(base + "/latest") == base + "/tag/v1.2.3"
        assert updates._resolve(base + "/tag/v1.2.3") == base + "/tag/v1.2.3"
    finally:
        server.shutdown()


def test_only_github_links_are_used():
    body = {"tag_name": "v9.0.0", "html_url": "https://evil.example/x",
            "assets": [{"name": "Setup.exe", "browser_download_url": "https://evil.example/Setup.exe"}]}
    assert updates.latest(lambda url: json.dumps(body).encode(), no_page).url == updates.RELEASES_PAGE


def test_once_a_day_and_one_announcement(store):
    assert updates.due(store, NOW)
    newer = Release(bump(__version__), "https://github.com/x")
    updates.remember(store, NOW, newer)
    assert not updates.due(store, NOW + timedelta(hours=23)) and updates.due(store, NOW + timedelta(days=1))
    assert updates.known(store) == newer
    assert updates.should_announce(store, newer)
    updates.announced(store, newer)
    assert not updates.should_announce(store, newer)
    updates.remember(store, NOW, Release(__version__, "https://github.com/x"))
    assert updates.known(store) is None                       # already up to date


def watcher(store, fetch, settings=None):
    w = UpdateWatcher(store, fetch=fetch, resolve=no_page, clock=lambda: NOW,
                      load_settings=lambda: settings or paths.Settings())
    seen = {"changed": 0, "announce": [], "result": []}
    w.changed.connect(lambda: seen.__setitem__("changed", seen["changed"] + 1))
    w.announce.connect(seen["announce"].append)
    w.result.connect(seen["result"].append)
    return w, seen


def test_watcher_announces_a_new_version_once(store, qtbot):
    tag = "v" + bump(__version__)
    w, seen = watcher(store, answer(tag, ["ITPostsForYou-Setup.exe"]))
    assert w.maybe_check()
    qtbot.waitUntil(lambda: not w.checking)
    assert seen["changed"] == 1 and [r.version for r in seen["announce"]] == [tag[1:]]
    assert not w.maybe_check()                                 # checked today already
    assert w.maybe_check(force=True)                           # "Check now"
    qtbot.waitUntil(lambda: not w.checking)
    assert len(seen["announce"]) == 1                          # no second pop-up for the same version
    assert seen["result"] == [f"Version {tag[1:]} is available (you have {__version__})."]


def test_watcher_when_switched_off_or_offline(store, qtbot):
    w, seen = watcher(store, answer("v99.0.0"), paths.Settings(check_for_updates=False))
    assert not w.maybe_check()
    w, seen = watcher(store, failing(urllib.error.URLError("offline")))
    assert w.maybe_check(force=True)
    qtbot.waitUntil(lambda: not w.checking)
    assert seen["result"] == ["Couldn't check: Couldn't reach GitHub. Check the internet connection."]
    assert updates.due(store, NOW)                             # it tries again later


def test_up_to_date(store, qtbot):
    w, seen = watcher(store, answer("v" + __version__))
    w.maybe_check(force=True)
    qtbot.waitUntil(lambda: not w.checking)
    assert seen["result"] == [f"You have the newest version ({__version__})."] and not seen["announce"]


def test_home_banner_and_settings(store, qtbot, tmp_path):
    from itposts.app.window import MainWindow

    win = MainWindow(store, settings_file=tmp_path / "w.ini")
    qtbot.addWidget(win)
    win.show()
    home, settings = win.screens["Home"], win.screens["Settings"]
    assert home.update_card.isHidden()
    w, seen = watcher(store, answer("v" + bump(__version__), ["ITPostsForYou-Setup.exe"]))
    win.attach_updates(w)
    settings.check_now_button.click()
    assert settings.update_note.text() == "Checking…" and not settings.check_now_button.isEnabled()
    qtbot.waitUntil(lambda: not w.checking)
    assert "is available" in settings.update_note.text() and settings.check_now_button.isEnabled()
    assert not home.update_card.isHidden() and bump(__version__) in home.update_text.text()
    opened = []
    home.open_url = opened.append
    home.download_button.click()
    assert opened and opened[0].endswith("ITPostsForYou-Setup.exe")
    settings.check_updates.setChecked(False)
    assert paths.Settings.load().check_for_updates is False
    win._minute.stop()
