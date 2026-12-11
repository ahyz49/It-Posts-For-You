"""Is a newer version out? Reads the latest release on GitHub (the app's download page).

Two ways, so a busy or rate-limited GitHub doesn't stop it: first GitHub's API (which names the
Setup file), and if that refuses (it allows 60 requests an hour per internet address, and many
homes share one address), the releases page itself, whose "latest" link redirects to the newest
release's tag.

At most once a day (``due``), in the background. Nothing about the user is sent: it is a plain
download of public release information, the same as opening the releases page in a browser.
Results are kept in the database state, so the window knows about an update after a restart
without asking again.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from itposts import APP_NAME, __version__

REPO = "ahyz49/It-Posts-For-You"
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
EVERY = timedelta(days=1)

CHECKED_AT = "update.checked_at"
LATEST = "update.latest"            # "<version> <download url>" of the newest release seen
NOTIFIED = "update.notified"        # the version already announced with a pop-up

Fetch = Callable[[str], bytes]
Resolve = Callable[[str], str]      # a URL -> where it redirects to


class UpdateError(Exception):
    """The check didn't work (offline, GitHub unavailable, unexpected answer). Message for the user."""


@dataclass(frozen=True)
class Release:
    version: str
    url: str                 # the Setup.exe itself when the release has one, else the release page

    @property
    def newer(self) -> bool:
        return is_newer(self.version, __version__)


def version_tuple(text: str) -> tuple[int, ...]:
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", text.strip())
    if not m:
        raise ValueError(f"not a version: {text!r}")
    return tuple(int(x) for x in m.group(1).split("."))


def is_newer(candidate: str, current: str) -> bool:
    try:
        a, b = version_tuple(candidate), version_tuple(current)
    except ValueError:
        return False
    width = max(len(a), len(b))
    return a + (0,) * (width - len(a)) > b + (0,) * (width - len(b))


def _download(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME.replace(' ', '')}/{__version__}",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None                                   # report the redirect instead of following it


def _resolve(url: str) -> str:
    """Where ``url`` redirects to (``url`` itself if it doesn't)."""
    opener = urllib.request.build_opener(_NoRedirect)
    req = urllib.request.Request(url, method="HEAD",
                                 headers={"User-Agent": f"{APP_NAME.replace(' ', '')}/{__version__}"})
    try:
        with opener.open(req, timeout=20) as resp:
            return resp.geturl()
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
            return urllib.parse.urljoin(url, e.headers["Location"])
        raise


_TAG_IN_URL = re.compile(r"^https://github\.com/" + re.escape(REPO) + r"/releases/tag/(v?\d+(?:\.\d+)*)/?$",
                         re.IGNORECASE)


def _latest_from_page(resolve: Resolve) -> Release | None:
    try:
        where = resolve(RELEASES_PAGE)
    except urllib.error.HTTPError as e:
        raise UpdateError(f"GitHub answered {e.code}. It will try again later.") from None
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, ValueError):
        raise UpdateError("Couldn't reach GitHub. Check the internet connection.") from None
    m = _TAG_IN_URL.match(where)
    if m is None:
        if where.rstrip("/").lower().endswith("/releases"):
            return None                               # no release published yet
        raise UpdateError("GitHub sent an answer this version doesn't understand.")
    version = ".".join(str(n) for n in version_tuple(m.group(1)))
    return Release(version, where)


def latest(fetch: Fetch = _download, resolve: Resolve = _resolve) -> Release | None:
    """The newest published release, or None if there is none yet."""
    try:
        return _latest_from_api(fetch)
    except UpdateError:
        return _latest_from_page(resolve)             # the API refused or answered oddly: ask the page


def _latest_from_api(fetch: Fetch) -> Release | None:
    try:
        data = json.loads(fetch(LATEST_URL))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise UpdateError(f"GitHub answered {e.code}. It will try again later.") from None
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
        raise UpdateError("Couldn't reach GitHub. Check the internet connection.") from None
    except ValueError:
        raise UpdateError("GitHub sent an answer this version doesn't understand.") from None
    if not isinstance(data, dict) or not isinstance(data.get("tag_name"), str):
        raise UpdateError("GitHub sent an answer this version doesn't understand.")
    try:
        version = ".".join(str(n) for n in version_tuple(data["tag_name"]))
    except ValueError:
        raise UpdateError(f"The latest release has an unusual name ({data['tag_name'][:30]}).") from None
    url = data.get("html_url") or RELEASES_PAGE
    for asset in data.get("assets") or []:
        name = str(asset.get("name", ""))
        if name.lower().endswith(".exe") and "setup" in name.lower() and asset.get("browser_download_url"):
            url = asset["browser_download_url"]
            break
    if not str(url).startswith("https://github.com/"):          # only ever send people to GitHub
        url = RELEASES_PAGE
    return Release(version, url)


# what the app remembers (database state) -----------------------------------------------------
def due(store, now: datetime) -> bool:
    last = store.get_state(CHECKED_AT)
    try:
        return last is None or now - datetime.fromisoformat(last) >= EVERY
    except ValueError:
        return True


def remember(store, now: datetime, release: Release | None) -> None:
    store.set_state(CHECKED_AT, now.isoformat(timespec="seconds"))
    if release is not None:
        store.set_state(LATEST, f"{release.version} {release.url}")


def known(store) -> Release | None:
    """The newest release seen, if it is newer than this app."""
    value = store.get_state(LATEST)
    if not value or " " not in value:
        return None
    version, url = value.split(" ", 1)
    release = Release(version, url)
    return release if release.newer else None


def should_announce(store, release: Release) -> bool:
    """One pop-up per new version."""
    return store.get_state(NOTIFIED) != release.version


def announced(store, release: Release) -> None:
    store.set_state(NOTIFIED, release.version)
