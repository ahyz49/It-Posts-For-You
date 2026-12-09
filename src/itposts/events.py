"""What happened, in words the user understands, and where it goes.

The scheduler (and ``post-now``) produce ``Event``s. ``EventStream.emit`` sends each one to:
  1. the database (the in-app activity log reads it; kept for 90 days),
  2. the log file (logs/itposts.log),
  3. every listener that subscribed (the Phase 2 window updates its activity list),
  4. the notifier, for events that need the user, as a Windows notification. Repeats about the
     same thing (the same queue running low, the same Page needing a reconnect) are notified at
     most once every 12 hours; they are still saved and logged.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from itposts.log import get_logger, redact

log = get_logger()

KEEP_FOR = timedelta(days=90)
QUIET = timedelta(hours=12)


class EventKind(StrEnum):
    POSTED = "posted"
    FAILED = "failed"            # gave up on a post (shown as an error)
    RETRYING = "retrying"        # a temporary problem; will try again
    QUEUE_EMPTY = "queue_empty"  # a post was skipped: add more content
    QUEUE_LOW = "queue_low"      # only a few items left
    MISSED = "missed"            # the PC was off or asleep for too long
    RECONNECT = "reconnect"      # a Page connection must be renewed
    LIMIT = "limit"              # Facebook's Reel limit reached; posting later


TITLES = {
    EventKind.POSTED: "Posted",
    EventKind.FAILED: "A post failed",
    EventKind.RETRYING: "Trying again later",
    EventKind.QUEUE_EMPTY: "Add more content",
    EventKind.QUEUE_LOW: "Content running low",
    EventKind.MISSED: "Missed posts",
    EventKind.RECONNECT: "Reconnect a Page",
    EventKind.LIMIT: "Reel limit reached",
}

ATTENTION = frozenset({EventKind.FAILED, EventKind.QUEUE_EMPTY, EventKind.RECONNECT, EventKind.MISSED})
NOTIFY = ATTENTION | {EventKind.QUEUE_LOW, EventKind.LIMIT}


@dataclass(frozen=True)
class Event:
    kind: EventKind
    message: str
    at: datetime
    page_id: int | None = None
    job_key: str | None = None
    topic: str | None = None     # what it is about, so repeats can be grouped ("queue:3:photo")

    @property
    def needs_attention(self) -> bool:
        return self.kind in ATTENTION

    @property
    def title(self) -> str:
        return TITLES[self.kind]


Listener = Callable[[Event], None]


class EventStream:
    def __init__(self, store, *, notify: Listener | None = None, notify_posted: bool = False,
                 quiet: timedelta = QUIET):
        self.store, self.notify = store, notify
        self.notify_posted, self.quiet = notify_posted, quiet
        self._listeners: list[Listener] = []

    def subscribe(self, listener: Listener) -> None:
        self._listeners.append(listener)

    def emit(self, events: Iterable[Event]) -> None:
        for e in events:
            notify = self._should_notify(e)
            self.store.add_event(e.at, e.kind, redact(e.message), page_id=e.page_id, job_key=e.job_key,
                                 topic=e.topic, notified=notify)
            log.log(logging.WARNING if e.needs_attention else logging.INFO, "%s: %s", e.kind, e.message)
            for listener in self._listeners:
                self._call(listener, e)
            if notify:
                self._call(self.notify, e)

    def prune(self, now: datetime) -> int:
        """Forget events older than 90 days. Call now and then (e.g. once a day)."""
        return self.store.prune_events(now - KEEP_FOR)

    def _should_notify(self, e: Event) -> bool:
        if self.notify is None:
            return False
        if e.kind not in NOTIFY and not (self.notify_posted and e.kind == EventKind.POSTED):
            return False
        if e.topic:
            last = self.store.last_notified(e.kind, e.topic)
            if last is not None and e.at - last < self.quiet:
                return False
        return True

    @staticmethod
    def _call(fn: Listener, e: Event) -> None:
        try:
            fn(e)
        except Exception:  # noqa: BLE001 - a broken listener must not stop posting
            log.exception("an event listener failed")
