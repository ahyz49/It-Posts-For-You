"""Connecting Facebook Pages and checking that the connections still work.

Flow (what the setup wizard will drive, and what ``itposts connect`` does now):

1. The user creates their own Facebook app and copies its App ID and App Secret.
2. In Graph API Explorer they generate a short-lived *user* token with REQUIRED_SCOPES.
3. ``exchange_token`` swaps it for a long-lived user token (about 60 days).
4. ``list_pages`` reads the Pages they manage; Page tokens derived from a long-lived user
   token do not expire.
5. ``save_pages`` stores the chosen Pages in the database and their tokens in the vault.

``check_pages`` later confirms, per Page, that the token is present, valid, belongs to that
Page, carries the needed permissions and actually works.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from itposts.db import Page, Store
from itposts.facebook.graph import GraphClient, GraphError
from itposts.log import get_logger, register_secret
from itposts.vault import Vault

REQUIRED_SCOPES = ("pages_show_list", "pages_manage_posts", "pages_read_engagement")
# Facebook Page "tasks" (roles) that allow publishing.
PUBLISH_TASKS = {"CREATE_CONTENT", "MANAGE"}
SOON = timedelta(days=14)

log = get_logger()


class ConnectError(RuntimeError):
    """A connection step failed; the message is meant for the user."""


@dataclass(frozen=True)
class PageInfo:
    id: str
    name: str
    access_token: str = field(repr=False)
    tasks: tuple[str, ...] = ()

    @property
    def can_publish(self) -> bool:
        return not self.tasks or bool(PUBLISH_TASKS & set(self.tasks))


@dataclass(frozen=True)
class TokenInfo:
    is_valid: bool
    type: str
    app_id: str
    profile_id: str
    scopes: frozenset[str]
    expires_at: int           # 0 = never
    data_access_expires_at: int
    error: str = ""


@dataclass
class PageHealth:
    page: Page
    ok: bool
    problems: list[str] = field(default_factory=list)  # stop posting until fixed
    warnings: list[str] = field(default_factory=list)  # still posts, but needs attention soon


# ----------------------------------------------------------------------------- steps
def exchange_token(client: GraphClient, app_id: str, app_secret: str, short_token: str) -> str:
    app_id, app_secret, short_token = app_id.strip(), app_secret.strip(), short_token.strip()
    if not app_id.isdigit():
        raise ConnectError("The App ID should be a number (App settings → Basic → App ID).")
    for s in (app_secret, short_token):
        register_secret(s)
    try:
        out = client.get(
            "oauth/access_token",
            grant_type="fb_exchange_token",
            client_id=app_id,
            client_secret=app_secret,
            fb_exchange_token=short_token,
        )
    except GraphError as e:
        if e.is_auth_error or e.code in (1, 100, 101):
            raise ConnectError(
                "Facebook didn't accept these details. Check that the App ID and App Secret belong to "
                "the same app you picked in Graph API Explorer, and that the token was copied in full "
                f"and is less than an hour old. (Facebook said: {e.message})"
            ) from None
        raise ConnectError(e.friendly()) from None
    token = out.get("access_token")
    if not token:
        raise ConnectError("Facebook didn't return a long-lived token. Please try again.")
    register_secret(token)
    return token


def list_pages(client: GraphClient, user_token: str) -> list[PageInfo]:
    try:
        rows = client.get_all("me/accounts", access_token=user_token, fields="id,name,access_token,tasks",
                              limit=100)
    except GraphError as e:
        raise ConnectError(e.friendly()) from None
    pages = []
    for r in rows:
        if not r.get("access_token"):
            continue  # no publishing rights on this Page
        register_secret(r["access_token"])
        pages.append(PageInfo(r["id"], r.get("name", r["id"]), r["access_token"], tuple(r.get("tasks", ()))))
    if not pages:
        raise ConnectError(
            "No Pages found. When generating the token, tick your Page(s) in the Facebook pop-up and "
            f"add these permissions: {', '.join(REQUIRED_SCOPES)}."
        )
    return pages


def debug_token(client: GraphClient, app_id: str, app_secret: str, token: str) -> TokenInfo:
    out = client.get("debug_token", input_token=token, access_token=f"{app_id}|{app_secret}")
    d = out.get("data", {})
    return TokenInfo(
        is_valid=bool(d.get("is_valid")),
        type=d.get("type", ""),
        app_id=str(d.get("app_id", "")),
        profile_id=str(d.get("profile_id", "")),
        scopes=frozenset(d.get("scopes", ())),
        expires_at=int(d.get("expires_at", 0) or 0),
        data_access_expires_at=int(d.get("data_access_expires_at", 0) or 0),
        error=(d.get("error") or {}).get("message", ""),
    )


def save_pages(store: Store, vault: Vault, pages: Iterable[PageInfo]) -> list[int]:
    """Store Pages (adding new ones, refreshing reconnected ones) and their tokens."""
    ids = []
    for p in pages:
        vault.set_page_token(p.id, p.access_token)  # token first: a page row without a token is useless
        ids.append(store.upsert_page(p.id, p.name))
        log.info("connected page %s (%s)", p.name, p.id)
    return ids


def connect(
    client: GraphClient,
    store: Store,
    vault: Vault,
    app_id: str,
    app_secret: str,
    short_token: str,
    choose=lambda pages: pages,
) -> list[PageInfo]:
    """The whole flow. ``choose`` picks which of the found Pages to connect (default: all)."""
    long_token = exchange_token(client, app_id, app_secret, short_token)
    found = list_pages(client, long_token)
    chosen = [p for p in choose(found)]
    return finish_connect(store, vault, app_secret, chosen)


def finish_connect(store: Store, vault: Vault, app_secret: str, chosen: list[PageInfo]) -> list[PageInfo]:
    """The last step: save the App Secret and the chosen Pages with their tokens."""
    if not chosen:
        raise ConnectError("No Pages were selected.")
    blocked = [p.name for p in chosen if not p.can_publish]
    if blocked:
        raise ConnectError(
            f"Your role on {', '.join(blocked)} doesn't allow publishing. You need Content or full control."
        )
    vault.set_app_secret(app_secret.strip())
    save_pages(store, vault, chosen)
    return chosen


# ----------------------------------------------------------------------------- health
def check_pages(
    client: GraphClient,
    store: Store,
    vault: Vault,
    app_id: str,
    now: datetime | None = None,
) -> list[PageHealth]:
    now = now or datetime.now(UTC)
    app_secret = vault.get_app_secret()
    results = []
    for page in store.list_pages():
        h = PageHealth(page, ok=True)
        results.append(h)
        token = vault.get_page_token(page.fb_page_id)
        if not token:
            h.problems.append("No saved connection for this Page. Reconnect it on the Pages screen.")
            continue
        if app_secret and app_id:
            try:
                info = debug_token(client, app_id, app_secret, token)
            except GraphError as e:
                h.warnings.append(f"Couldn't run the full check: {e.friendly()}")
            else:
                _judge_token(info, page, app_id, now, h)
        else:
            h.warnings.append("App ID or App Secret not saved; only a basic check was possible.")
        if not h.problems:  # final proof: the Page token can actually read its Page
            try:
                me = client.get(page.fb_page_id, fields="id,name", access_token=token)
                if me.get("name") and me["name"] != page.name:
                    store.upsert_page(page.fb_page_id, me["name"])  # renamed on Facebook
            except GraphError as e:
                (h.warnings if e.is_transient else h.problems).append(e.friendly())
    for h in results:
        h.ok = not h.problems
        for msg in h.problems:
            log.warning("page %s: %s", h.page.name, msg)
    return results


def _judge_token(info: TokenInfo, page: Page, app_id: str, now: datetime, h: PageHealth) -> None:
    if not info.is_valid:
        h.problems.append("Facebook says this connection is no longer valid"
                          + (f" ({info.error})" if info.error else "") + ". Reconnect the Page.")
        return
    if info.type and info.type != "PAGE":
        h.problems.append("The saved token is not a Page token. Reconnect the Page.")
    if info.profile_id and info.profile_id != page.fb_page_id:
        h.problems.append("The saved token belongs to a different Page. Reconnect the Page.")
    if info.app_id and info.app_id != app_id:
        h.problems.append("The saved token was made with a different Facebook app. Reconnect the Page.")
    missing = [s for s in REQUIRED_SCOPES if s not in info.scopes]
    if missing:
        h.problems.append(f"Missing permission(s): {', '.join(missing)}. Reconnect and tick them all.")
    if info.expires_at:
        when = datetime.fromtimestamp(info.expires_at, UTC)
        msg = f"This connection expires on {when:%Y-%m-%d}. Reconnect the Page to get one that never expires."
        (h.problems if when <= now else h.warnings).append(msg)
    if info.data_access_expires_at:
        when = datetime.fromtimestamp(info.data_access_expires_at, UTC)
        if when <= now + SOON:
            h.warnings.append(
                f"Facebook asks you to re-confirm access by {when:%Y-%m-%d}. Reconnecting the Page renews it."
            )
