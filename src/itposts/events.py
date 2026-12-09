"""What happened, in words the user understands. The scheduler reports through these; task 9
adds the stream (in-app log, Windows notifications) that shows them."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class EventKind(StrEnum):
    POSTED = "posted"
    FAILED = "failed"            # gave up on a post (shown as an error)
    RETRYING = "retrying"        # a temporary problem; will try again
    QUEUE_EMPTY = "queue_empty"  # a post was skipped: add more content
    QUEUE_LOW = "queue_low"      # only a few items left
    MISSED = "missed"            # the PC was off or asleep for too long
    RECONNECT = "reconnect"      # a Page connection must be renewed
    LIMIT = "limit"              # Facebook's Reel limit reached; posting later


@dataclass(frozen=True)
class Event:
    kind: EventKind
    message: str
    at: datetime
    page_id: int | None = None
    job_key: str | None = None

    @property
    def needs_attention(self) -> bool:
        return self.kind in (EventKind.FAILED, EventKind.QUEUE_EMPTY, EventKind.RECONNECT, EventKind.MISSED)
