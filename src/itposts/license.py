"""Edition and feature switches: one place that says what this copy of the app may do.

The free edition has everything switched on. A paid edition (later) will set ``EDITION`` and
switch features here, and the code asks ``enabled("...")`` instead of checking editions itself.
Nothing is checked online, and nothing about the user leaves the PC.
"""

from __future__ import annotations

from dataclasses import dataclass

FREE = "Free"


@dataclass(frozen=True)
class Feature:
    key: str
    title: str


FEATURES = [
    Feature("pages.many", "Several Facebook Pages"),
    Feature("post.video", "Feed videos, Reels and video Stories"),
    Feature("post.story", "Stories"),
    Feature("quote_cards", "Quote cards"),
    Feature("schedule.one_off", "One-off posts on a set date"),
    Feature("updates.check", "Update checker"),
]
KEYS = {f.key for f in FEATURES}


@dataclass(frozen=True)
class License:
    edition: str = FREE
    off: frozenset[str] = frozenset()       # features switched off in this edition (none for Free)

    def enabled(self, key: str) -> bool:
        if key not in KEYS:
            raise KeyError(f"unknown feature {key!r}")
        return key not in self.off

    @property
    def description(self) -> str:
        if not self.off:
            return f"{self.edition} edition: everything included"
        return f"{self.edition} edition"


_current = License()


def current() -> License:
    return _current


def enabled(key: str) -> bool:
    return _current.enabled(key)
