"""The scheduler: turns weekly slots and one-off posts into publishing, safely.

Call ``tick()`` every half minute or so (task 10's ``itposts run`` does). Each tick:

1. Plans: finds slot times and one-off posts that came due since the last tick and claims each
   one as a *job*. Claiming picks the queue item once (so every Page gets the same item, even
   across a restart) and marks it used.
   - After downtime (PC off or asleep), only the latest missed time of each slot is posted, and
     only if it is at most ``catch_up`` old (12 hours by default). Older ones are reported as
     missed, never posted in a burst.
   - An empty queue skips that time and asks the user for more content; a nearly empty queue
     warns first.
2. Publishes every job Page that is waiting and due:
   - never twice: a Page that already has a 'posted' history row for the job is not posted again
     (the database also refuses a second 'posted' row);
   - temporary problems are retried after 5, 15, 60 and 180 minutes, then given up;
   - a broken Page connection stops that Page and asks the user to reconnect;
   - at most 30 Reels per Page per 24 hours (Facebook's limit for API Reels); more wait.

All schedule times are local wall-clock times, as the user sees them.
"""

from __future__ import annotations

import shutil
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

from itposts.db import COMPATIBLE, WEEKDAYS, ItemKind, PostType, Store
from itposts.events import Event, EventKind
from itposts.facebook.publish import REELS_PER_24H
from itposts.log import get_logger
from itposts.media import MediaError
from itposts.platform import PostRequest, Publisher, PublishError
from itposts.prepare import prepare
from itposts.vault import VaultUnavailableError

log = get_logger()

CATCH_UP = timedelta(hours=12)
RETRY_AFTER = (timedelta(minutes=5), timedelta(minutes=15), timedelta(hours=1), timedelta(hours=3))
MAX_ATTEMPTS = len(RETRY_AFTER) + 1
LOW_QUEUE = 3


def slot_times(weekdays: list[str], hhmm: str, after: datetime, until: datetime) -> list[datetime]:
    """The slot's times t with after < t <= until, oldest first."""
    hour, minute = map(int, hhmm.split(":"))
    days = {WEEKDAYS.index(d) for d in weekdays}
    out, day = [], after.date()
    while day <= until.date():
        if day.weekday() in days:
            t = datetime.combine(day, time(hour, minute))
            if after < t <= until:
                out.append(t)
        day += timedelta(days=1)
    return out


def slot_key(slot_id: int, t: datetime) -> str:
    return f"slot:{slot_id}@{t:%Y-%m-%dT%H:%M}"


def _local(utc_iso: str) -> datetime:
    return datetime.fromisoformat(utc_iso).astimezone().replace(tzinfo=None)


def _when(t: datetime) -> str:
    return f"{t:%a %d %b %H:%M}"


# ---------------------------------------------------------------- the user's changes to one occurrence

SKIPPED_BY_YOU = "skipped by you"


def skip_occurrence(store: Store, source: str, source_id: int, t: datetime) -> str | None:
    """Skip one time of a weekly slot (its item stays in the queue), or cancel a one-off post.
    Raises ValueError if posting it has already begun. Returns a library file that only the
    cancelled one-off post used (to tidy up), if any."""
    if source == "fixed":
        return store.cancel_fixed_post(source_id)
    slot = _slot_at(store, source_id, t)
    try:
        store.create_job(slot_key(slot.id, t), "slot", slot.id, t, slot.post_type, None, slot.page_ids,
                         status="skipped", note=SKIPPED_BY_YOU)
    except sqlite3.IntegrityError:
        raise ValueError("it has already been posted, skipped or started") from None
    return None


def _slot_at(store: Store, slot_id: int, t: datetime):
    """The slot, if t is one of its times (it may have been edited since the list was shown)."""
    slot = store.get_slot(slot_id)
    if slot is None:
        raise ValueError("that posting time no longer exists")
    if t not in slot_times(slot.weekdays, slot.time, t - timedelta(minutes=1), t):
        raise ValueError("that posting time was changed meanwhile")
    return slot


def undo_skip(store: Store, job_key: str, now: datetime) -> None:
    job = store.get_job(job_key)
    if job is None or job["status"] != "skipped" or job["note"] != SKIPPED_BY_YOU:
        raise ValueError("it isn't skipped any more")
    if datetime.fromisoformat(job["due_at"]) <= now:
        raise ValueError("its time has passed")
    store.delete_job(job_key)


def post_now(store: Store, source: str, source_id: int, t: datetime, item_id: int | None,
             now: datetime) -> str:
    """Post one occurrence at once, with the content the plan showed for it. Its planned time then
    posts nothing more. Returns the job key; the scheduler publishes it at its next check."""
    if source == "fixed":
        fp = store.get_fixed_post(source_id)
        if fp is None or store.fixed_post_started(source_id):
            raise ValueError("it has already been posted, cancelled or started")
        key, ptype, page_ids, item_id = f"fixed:{fp.id}", fp.post_type, fp.page_ids, fp.item_id
    else:
        slot = _slot_at(store, source_id, t)
        key, ptype, page_ids = slot_key(slot.id, t), slot.post_type, slot.page_ids
    if item_id is None:
        raise ValueError("there's nothing to post: its queue has no suitable content")
    item = store.get_item(item_id)
    if item is None or item.kind not in COMPATIBLE[ptype]:
        raise ValueError("its content was deleted or changed")
    on = {p.id for p in store.list_pages(enabled_only=True)}
    off = [p for p in page_ids if p not in on]
    if len(off) == len(page_ids):
        raise ValueError("all its Pages are switched off")
    try:
        store.claim_now(key, source, source_id, now, ptype, item_id, page_ids, skipped_pages=off)
    except sqlite3.IntegrityError:
        raise ValueError("it has already been posted, skipped or started") from None
    return key


class Scheduler:
    def __init__(self, store: Store, vault, publisher: Publisher, work_dir: Path, *,
                 clock: Callable[[], datetime] = datetime.now,
                 prepare_options: Callable[[], dict] = dict,
                 prepare_fn=prepare, catch_up: timedelta = CATCH_UP, low_queue: int = LOW_QUEUE):
        self.store, self.vault, self.publisher = store, vault, publisher
        self.work_dir, self.clock = work_dir, clock
        self.prepare_options, self.prepare_fn = prepare_options, prepare_fn
        self.catch_up, self.low_queue = catch_up, low_queue
        self._ready: dict[str, PostRequest] = {}

    # ------------------------------------------------------------------ tick
    def tick(self) -> list[Event]:
        now = self.clock().replace(microsecond=0)
        events: list[Event] = []
        self._plan(now, events)
        for job in self.store.active_jobs():
            try:
                self._run_job(job, now, events)
            except Exception:  # noqa: BLE001 - one broken job must not stop the scheduler
                log.exception("unexpected problem with %s; will try again next time", job["job_key"])
        return events

    # ------------------------------------------------------------------ planning
    def _plan(self, now: datetime, events: list[Event]) -> None:
        last = self.store.get_state("last_tick")
        since = datetime.fromisoformat(last) if last else now   # first start: nothing old is due
        queues = dict(self.store.list_queues())

        for slot in self.store.list_slots(enabled_only=True):
            after = max(since, _local(slot.created_at)) if slot.created_at else since
            times = [t for t in slot_times(slot.weekdays, slot.time, after, now)
                     if not self.store.job_exists(slot_key(slot.id, t))]
            if not times:
                continue
            label = slot.name or f"{slot.post_type} at {slot.time}"
            latest, missed = times[-1], len(times) - 1
            if missed:
                events.append(Event(EventKind.MISSED, f"{missed} earlier time(s) of '{label}' passed "
                                    "while the PC was off or asleep; only the latest is posted.", now))
            key = slot_key(slot.id, latest)
            if now - latest > self.catch_up:
                self.store.create_job(key, "slot", slot.id, latest, slot.post_type, None, slot.page_ids,
                                      status="skipped", note="missed")
                events.append(Event(EventKind.MISSED, f"Missed '{label}' of {_when(latest)}: the PC was off "
                                    "or asleep for too long.", now, job_key=key))
                continue
            self._claim_slot(slot, latest, key, label, queues.get(slot.queue_id, "?"), now, events)

        for fp in self.store.list_fixed_posts("pending"):
            run_at = datetime.fromisoformat(fp.run_at)
            key = f"fixed:{fp.id}"
            if run_at > now or self.store.job_exists(key):
                continue
            if now - run_at > self.catch_up:
                self.store.create_job(key, "fixed", fp.id, run_at, fp.post_type, fp.item_id, fp.page_ids,
                                      status="skipped", note="missed")
                self.store.set_fixed_status(fp.id, "failed")
                events.append(Event(EventKind.MISSED, f"Missed the {fp.post_type} planned for "
                                    f"{_when(run_at)}: the PC was off or asleep for too long.", now,
                                    job_key=key))
                continue
            self.store.create_job(key, "fixed", fp.id, run_at, fp.post_type, fp.item_id, fp.page_ids,
                                  skipped_pages=self._off_pages(fp.page_ids), use_item=True)

        self.store.set_state("last_tick", now.isoformat(timespec="seconds"))

    def _off_pages(self, page_ids: list[int]) -> list[int]:
        on = {p.id for p in self.store.list_pages(enabled_only=True)}
        return [p for p in page_ids if p not in on]

    def _claim_slot(self, slot, t, key, label, queue, now, events) -> None:
        off = self._off_pages(slot.page_ids)
        if len(off) == len(slot.page_ids):     # every Page switched off: keep the item for later
            self.store.create_job(key, "slot", slot.id, t, slot.post_type, None, slot.page_ids,
                                  status="skipped", note="all Pages switched off", skipped_pages=off)
            return
        item = self.store.next_item(slot.queue_id, slot.post_type)
        if item is None:
            self.store.create_job(key, "slot", slot.id, t, slot.post_type, None, slot.page_ids,
                                  status="skipped", note="queue empty")
            events.append(Event(EventKind.QUEUE_EMPTY, f"Skipped '{label}' of {_when(t)}: the queue "
                                f"'{queue}' has no {slot.post_type} content left. Please add more.", now,
                                job_key=key, topic=f"queue:{slot.queue_id}:{slot.post_type}"))
            return
        self.store.create_job(key, "slot", slot.id, t, slot.post_type, item.id, slot.page_ids,
                              skipped_pages=off, use_item=True)
        left = self.store.remaining(slot.queue_id, slot.post_type)
        if left == 0:
            events.append(Event(EventKind.QUEUE_LOW, f"The queue '{queue}' is now out of {slot.post_type} "
                                "content; the next time will be skipped unless you add more.", now,
                                topic=f"queue:{slot.queue_id}:{slot.post_type}"))
        elif left <= self.low_queue:
            events.append(Event(EventKind.QUEUE_LOW, f"Only {left} {slot.post_type} item(s) left in the "
                                f"queue '{queue}'. Please add more soon.", now,
                                topic=f"queue:{slot.queue_id}:{slot.post_type}"))

    # ------------------------------------------------------------------ publishing
    def _run_job(self, job, now: datetime, events: list[Event]) -> None:
        key, ptype = job["job_key"], PostType(job["post_type"])
        due = [r for r in self.store.job_pages(key) if r["status"] == "waiting"
               and (r["next_try_at"] is None or datetime.fromisoformat(r["next_try_at"]) <= now)]
        if due:
            post = self._prepared(job, now, events)
            if post is not None:
                for row in due:
                    self._publish_one(job, ptype, post, row, now, events)
        self._finish_if_done(job)

    def _prepared(self, job, now, events) -> PostRequest | None:
        key = job["job_key"]
        if key in self._ready:
            return self._ready[key]
        item = self.store.get_item(job["item_id"]) if job["item_id"] is not None else None
        try:
            if item is None:
                raise MediaError("its content was deleted before it could be posted.")
            post = self.prepare_fn(
                PostType(job["post_type"]), self.work_dir / key.replace(":", "_").replace("@", "_"),
                file=Path(item.file_path) if item.file_path else None,
                text=item.text if item.kind == ItemKind.TEXT else "",
                quote=item.text if item.kind == ItemKind.QUOTE else "",
                title=item.title, description=item.description, **self.prepare_options(),
            ).request
        except (MediaError, ValueError, OSError) as e:
            for row in self.store.job_pages(key):
                if row["status"] == "waiting":
                    self.store.update_job_page(key, row["page_id"], status="failed", error=str(e))
                    self.store.record(key, row["page_id"], job["post_type"], "failed", item_id=job["item_id"],
                                      error=str(e), at=now)
            events.append(Event(EventKind.FAILED, f"Couldn't post the {job['post_type']} of "
                                f"{_when(datetime.fromisoformat(job['due_at']))}: {e}", now, job_key=key))
            return None
        self._ready[key] = post
        return post

    def _publish_one(self, job, ptype: PostType, post: PostRequest, row, now, events) -> None:
        key, item_id = job["job_key"], job["item_id"]
        page = self.store.get_page(row["page_id"])
        if page is None or not page.enabled:
            self.store.update_job_page(key, row["page_id"], status="skipped", error="Page is switched off")
            return
        if self.store.already_posted(key, page.id):       # e.g. a crash right after recording
            self.store.update_job_page(key, page.id, status="posted")
            return

        if ptype == PostType.REEL:
            recent = self.store.posted_since(page.id, ptype, now.astimezone(UTC) - timedelta(hours=24))
            if len(recent) >= REELS_PER_24H:
                free = recent[-REELS_PER_24H] + timedelta(hours=24, minutes=1)
                free_local = free.astimezone().replace(tzinfo=None)
                if row["next_try_at"] is None or datetime.fromisoformat(row["next_try_at"]) < free_local:
                    events.append(Event(EventKind.LIMIT, f"{page.name} already has {REELS_PER_24H} Reels "
                                        f"from the last 24 hours (Facebook's limit); this one waits until "
                                        f"{_when(free_local)}.", now, page.id, key, topic=f"reels:{page.id}"))
                self.store.update_job_page(key, page.id, next_try_at=free_local.isoformat(timespec="seconds"))
                return

        attempts = row["attempts"] + 1
        try:
            token = self.vault.get_page_token(page.fb_page_id)
            if not token:
                raise PublishError(f"{page.name} isn't connected any more. Reconnect it.", reconnect=True)
            result = self.publisher.publish(page.fb_page_id, token, post)
        except VaultUnavailableError as e:
            err = PublishError(str(e), retry=True)
        except PublishError as e:
            err = e
        except Exception as e:  # noqa: BLE001 - a bug in a publisher: retry rather than crash
            log.exception("publisher crashed")
            err = PublishError(f"Unexpected problem: {e}", retry=True)
        else:
            self.store.post_done(key, page.id, ptype, item_id, result.post_id, now)
            events.append(Event(EventKind.POSTED, f"Posted the {ptype} to {page.name}.", now, page.id, key))
            return

        self.store.record(key, page.id, ptype, "failed", item_id=item_id, error=err.message, at=now)
        if err.reconnect:
            self.store.update_job_page(key, page.id, status="failed", attempts=attempts, error=err.message)
            events.append(Event(EventKind.RECONNECT, f"Couldn't post to {page.name}: {err.message}", now,
                                page.id, key, topic=f"page:{page.id}"))
        elif err.retry and attempts < MAX_ATTEMPTS:
            again = now + RETRY_AFTER[attempts - 1]
            self.store.update_job_page(key, page.id, attempts=attempts, error=err.message,
                                       next_try_at=again.isoformat(timespec="seconds"))
            events.append(Event(EventKind.RETRYING, f"Couldn't post the {ptype} to {page.name} yet "
                                f"({err.message}). Trying again at {again:%H:%M}.", now, page.id, key))
        else:
            self.store.update_job_page(key, page.id, status="failed", attempts=attempts, error=err.message)
            events.append(Event(EventKind.FAILED, f"Gave up posting the {ptype} to {page.name}: "
                                f"{err.message}", now, page.id, key))

    def _finish_if_done(self, job) -> None:
        key = job["job_key"]
        rows = self.store.job_pages(key)
        if any(r["status"] == "waiting" for r in rows):
            return
        statuses = {r["status"] for r in rows}
        status = "done" if "posted" in statuses else "failed" if "failed" in statuses else "skipped"
        self.store.finish_job(key, status)
        if job["source"] == "fixed":
            self.store.set_fixed_status(job["source_id"], "done" if status == "done" else "failed")
        self._ready.pop(key, None)
        shutil.rmtree(self.work_dir / key.replace(":", "_").replace("@", "_"), ignore_errors=True)
