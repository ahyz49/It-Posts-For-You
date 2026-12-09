"""What every publishing platform must offer. Facebook Pages is the only one today; Instagram can
be added later as another ``Publisher`` without touching the scheduler or the interface.

The scheduler hands a publisher a ready-to-post ``PostRequest``: media already fixed to the right
shape (task 6), quote cards and Story text overlays already rendered (task 7). The publisher
only uploads and publishes.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from itposts.db import PostType


@dataclass(frozen=True)
class PostRequest:
    post_type: PostType
    file: Path | None = None   # photo or video, for every type except TEXT
    text: str = ""             # the post itself, for TEXT posts
    title: str = ""            # optional; see each publisher for where it goes
    description: str = ""      # optional


@dataclass(frozen=True)
class PublishResult:
    post_id: str               # the id to look the post up by (post, photo or video id)
    url: str = ""              # where to see it, when known


class PublishError(Exception):
    """Publishing failed. ``message`` is written for the user.

    retry:     worth trying again later (network, Facebook-side problem, rate limit)
    reconnect: the Page connection must be renewed before anything can post
    """

    def __init__(self, message: str, *, retry: bool = False, reconnect: bool = False):
        super().__init__(message)
        self.message, self.retry, self.reconnect = message, retry, reconnect


class Publisher(Protocol):
    def publish(self, page_id: str, token: str, post: PostRequest) -> PublishResult: ...
