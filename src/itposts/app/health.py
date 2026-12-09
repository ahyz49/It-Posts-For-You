"""Page health for the Pages screen: run the Phase 1 check and remember its result.

Results are kept in the database (``state`` key ``health:<page id>``), so the screen shows the
last result straight away, and the check itself runs in the background.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime

from itposts.app.context import AppContext
from itposts.db import Store, open_db
from itposts.facebook.connect import PageHealth, check_pages

OK, WARNING, PROBLEM = "ok", "warning", "problem"


@dataclass
class HealthRecord:
    state: str
    checked_at: datetime
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @classmethod
    def of(cls, h: PageHealth, at: datetime) -> HealthRecord:
        state = PROBLEM if h.problems else WARNING if h.warnings else OK
        return cls(state, at, list(h.problems), list(h.warnings))


def _key(page_id: int) -> str:
    return f"health:{page_id}"


def save_health(store: Store, page_id: int, rec: HealthRecord) -> None:
    store.set_state(_key(page_id), json.dumps({
        "state": rec.state, "checked_at": rec.checked_at.isoformat(timespec="seconds"),
        "problems": rec.problems, "warnings": rec.warnings}))


def load_health(store: Store, page_id: int) -> HealthRecord | None:
    raw = store.get_state(_key(page_id))
    if not raw:
        return None
    try:
        d = json.loads(raw)
        return HealthRecord(d["state"], datetime.fromisoformat(d["checked_at"]),
                            d.get("problems", []), d.get("warnings", []))
    except (ValueError, KeyError, TypeError):
        return None


def check_and_save(ctx: AppContext, now: datetime | None = None) -> int:
    """Check every Page (in a background thread: opens its own connection). Returns how many."""
    store = open_db(ctx.db_path)
    try:
        results = check_pages(ctx.make_graph(), store, ctx.vault, ctx.load_settings().fb_app_id)
        at = (now or datetime.now()).replace(microsecond=0)
        for h in results:
            save_health(store, h.page.id, HealthRecord.of(h, at))
        return len(results)
    finally:
        store.close()
