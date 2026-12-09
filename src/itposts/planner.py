"""Looks ahead: what the scheduler would post in the coming days, without posting or changing
anything. Used by ``itposts dry-run`` (and later by the calendar screen).

It walks the slot times and one-off posts in time order and hands out queue items the way the
scheduler will: each queue in order, only content the post type can use, each item once.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from itposts.db import COMPATIBLE, Item, ItemKind, PostType, Store
from itposts.facebook.publish import REELS_PER_24H
from itposts.scheduler import slot_key, slot_times


@dataclass
class Planned:
    at: datetime
    post_type: PostType
    pages: list[str]
    label: str                       # the slot's name, or "one-off"
    item: Item | None
    notes: list[str] = field(default_factory=list)
    source: str = ""                 # "slot" or "fixed"
    source_id: int = 0               # the slot's or one-off post's id
    key: str = ""                    # the scheduler's job key for this occurrence

    @property
    def content(self) -> str:
        it = self.item
        if it is None:
            return "(nothing: queue empty)"
        if it.kind in (ItemKind.TEXT, ItemKind.QUOTE):
            text = " ".join((it.text or "").split())
            short = text if len(text) <= 50 else text[:49] + "…"
            return f'{"quote" if it.kind == ItemKind.QUOTE else "text"}: "{short}"'
        return f"{it.kind}: {(it.file_path or '').replace(chr(92), '/').rsplit('/', 1)[-1]}"


def plan_ahead(store: Store, start: datetime, end: datetime) -> list[Planned]:
    pages = {p.id: p for p in store.list_pages()}
    queues = dict(store.list_queues())
    entries: list[tuple[datetime, int, Planned, int | None]] = []   # (time, order, plan, queue)

    for slot in store.list_slots(enabled_only=True):
        names = [pages[p].name for p in slot.page_ids if p in pages and pages[p].enabled]
        label = slot.name or f"{slot.post_type} at {slot.time}"
        for t in slot_times(slot.weekdays, slot.time, start, end):
            if store.job_exists(slot_key(slot.id, t)):
                continue
            plan = Planned(t, slot.post_type, names, label, None, source="slot", source_id=slot.id,
                           key=slot_key(slot.id, t))
            if not names:
                plan.notes.append("skipped: all its Pages are switched off")
            entries.append((t, slot.id, plan, slot.queue_id if names else None))

    for fp in store.list_fixed_posts("pending"):
        t = datetime.fromisoformat(fp.run_at)
        if start < t <= end and not store.job_exists(f"fixed:{fp.id}"):
            names = [pages[p].name for p in fp.page_ids if p in pages and pages[p].enabled]
            plan = Planned(t, fp.post_type, names, "one-off", store.get_item(fp.item_id), source="fixed",
                           source_id=fp.id, key=f"fixed:{fp.id}")
            entries.append((t, 0, plan, None))

    entries.sort(key=lambda e: (e[0], e[1]))
    taken: set[int] = {e[2].item.id for e in entries if e[2].item is not None}
    unused = {q: store.list_items(q) for q in queues}
    reels: dict[str, list[datetime]] = {}
    for p in pages.values():
        since = start.astimezone(UTC) - timedelta(hours=24)
        reels[p.name] = [t.astimezone().replace(tzinfo=None)
                         for t in store.posted_since(p.id, PostType.REEL, since)]

    out = []
    for t, _, plan, queue_id in entries:
        if queue_id is not None:
            ok = COMPATIBLE[plan.post_type]
            fits = (i for i in unused.get(queue_id, []) if i.kind in ok and i.id not in taken)
            plan.item = next(fits, None)
            if plan.item is None:
                plan.notes.append(f"skipped: the queue '{queues.get(queue_id, '?')}' has no "
                                  f"{plan.post_type} content left by then")
            else:
                taken.add(plan.item.id)
        if plan.post_type == PostType.REEL and plan.item is not None:
            for name in plan.pages:
                recent = [r for r in reels.setdefault(name, []) if t - r < timedelta(hours=24)]
                if len(recent) >= REELS_PER_24H:
                    plan.notes.append(f"{name}: over Facebook's {REELS_PER_24H} Reels a day, so it waits")
                recent.append(t)
                reels[name] = recent
        out.append(plan)
    return out
