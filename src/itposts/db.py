"""SQLite storage for pages, content, queues, schedule and post history.

The schema version lives in SQLite's built-in ``PRAGMA user_version``. Each entry of
``MIGRATIONS`` upgrades the database by one version; ``open_db`` applies whatever is missing,
so a database made by an older version of the app is upgraded in place on first start.

Page access tokens are NOT stored here (they go to Windows Credential Manager, task 3).
Schedule times are local wall-clock times ("09:30", "2026-12-24T18:00"); bookkeeping
timestamps (created_at) are UTC.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path


class PostType(StrEnum):
    PHOTO = "photo"
    TEXT = "text"
    VIDEO = "video"
    REEL = "reel"
    STORY = "story"


class ItemKind(StrEnum):
    IMAGE = "image"
    VIDEO = "video"
    TEXT = "text"
    QUOTE = "quote"  # text rendered into a quote card at posting time


# Which kinds of content each post type can publish.
COMPATIBLE: dict[PostType, frozenset[ItemKind]] = {
    PostType.PHOTO: frozenset({ItemKind.IMAGE, ItemKind.QUOTE}),
    PostType.TEXT: frozenset({ItemKind.TEXT}),
    PostType.VIDEO: frozenset({ItemKind.VIDEO}),
    PostType.REEL: frozenset({ItemKind.VIDEO}),
    PostType.STORY: frozenset({ItemKind.IMAGE, ItemKind.VIDEO, ItemKind.QUOTE}),
}

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")  # index = datetime.weekday()


def weekdays_to_mask(days: Iterable[str]) -> int:
    mask = 0
    for d in days:
        key = d.strip().lower()[:3]
        if key not in WEEKDAYS:
            raise ValueError(f"unknown weekday: {d!r}")
        mask |= 1 << WEEKDAYS.index(key)
    if not mask:
        raise ValueError("pick at least one weekday")
    return mask


def mask_to_weekdays(mask: int) -> list[str]:
    return [d for i, d in enumerate(WEEKDAYS) if mask & (1 << i)]


def _check_time(hhmm: str) -> str:
    try:
        return datetime.strptime(hhmm, "%H:%M").strftime("%H:%M")
    except ValueError:
        raise ValueError(f"time must be HH:MM (24-hour), got {hhmm!r}") from None


# Items planned as a one-off post are kept for it: weekly slots don't take them.
_NOT_RESERVED = "id NOT IN (SELECT item_id FROM fixed_posts WHERE status = 'pending')"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


_POST_TYPES = ", ".join(f"'{t}'" for t in PostType)
_KINDS = ", ".join(f"'{k}'" for k in ItemKind)

MIGRATIONS: list[str] = [
    # version 1
    f"""
    CREATE TABLE pages (
        id          INTEGER PRIMARY KEY,
        fb_page_id  TEXT NOT NULL UNIQUE,
        name        TEXT NOT NULL,
        enabled     INTEGER NOT NULL DEFAULT 1,
        created_at  TEXT NOT NULL
    );

    CREATE TABLE queues (
        id          INTEGER PRIMARY KEY,
        name        TEXT NOT NULL UNIQUE,
        created_at  TEXT NOT NULL
    );

    CREATE TABLE items (
        id          INTEGER PRIMARY KEY,
        kind        TEXT NOT NULL CHECK (kind IN ({_KINDS})),
        file_path   TEXT,
        text        TEXT,
        title       TEXT NOT NULL DEFAULT '',
        description TEXT NOT NULL DEFAULT '',
        queue_id    INTEGER REFERENCES queues(id) ON DELETE SET NULL,
        position    INTEGER NOT NULL DEFAULT 0,
        used_at     TEXT,
        created_at  TEXT NOT NULL,
        CHECK (kind IN ('text', 'quote') OR file_path IS NOT NULL),
        CHECK (kind NOT IN ('text', 'quote') OR text IS NOT NULL)
    );
    CREATE INDEX items_queue ON items(queue_id, used_at, position);

    CREATE TABLE slots (
        id          INTEGER PRIMARY KEY,
        name        TEXT NOT NULL DEFAULT '',
        weekdays    INTEGER NOT NULL CHECK (weekdays BETWEEN 1 AND 127),
        time        TEXT NOT NULL,
        post_type   TEXT NOT NULL CHECK (post_type IN ({_POST_TYPES})),
        queue_id    INTEGER NOT NULL REFERENCES queues(id) ON DELETE CASCADE,
        enabled     INTEGER NOT NULL DEFAULT 1,
        created_at  TEXT NOT NULL
    );

    CREATE TABLE slot_pages (
        slot_id     INTEGER NOT NULL REFERENCES slots(id) ON DELETE CASCADE,
        page_id     INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
        PRIMARY KEY (slot_id, page_id)
    );

    CREATE TABLE fixed_posts (
        id          INTEGER PRIMARY KEY,
        item_id     INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
        post_type   TEXT NOT NULL CHECK (post_type IN ({_POST_TYPES})),
        run_at      TEXT NOT NULL,
        status      TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'done', 'failed', 'cancelled')),
        created_at  TEXT NOT NULL
    );
    CREATE INDEX fixed_posts_due ON fixed_posts(status, run_at);

    CREATE TABLE fixed_post_pages (
        fixed_post_id INTEGER NOT NULL REFERENCES fixed_posts(id) ON DELETE CASCADE,
        page_id       INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
        PRIMARY KEY (fixed_post_id, page_id)
    );

    -- One row per attempt to publish one job on one page. job_key identifies the scheduled
    -- occurrence (e.g. "slot:3@2026-12-10T09:00", "fixed:7", "manual:<uuid>"); a 'posted' row
    -- for (job_key, page_id) means never publish that occurrence to that page again.
    CREATE TABLE history (
        id          INTEGER PRIMARY KEY,
        job_key     TEXT NOT NULL,
        page_id     INTEGER REFERENCES pages(id) ON DELETE SET NULL,
        item_id     INTEGER REFERENCES items(id) ON DELETE SET NULL,
        post_type   TEXT NOT NULL CHECK (post_type IN ({_POST_TYPES})),
        status      TEXT NOT NULL CHECK (status IN ('posted', 'failed', 'skipped')),
        fb_post_id  TEXT,
        error       TEXT,
        created_at  TEXT NOT NULL
    );
    CREATE UNIQUE INDEX history_once ON history(job_key, page_id) WHERE status = 'posted';
    CREATE INDEX history_recent ON history(created_at);
    """,
    # version 2: the scheduler (task 8)
    f"""
    -- Small key/value store, e.g. when the scheduler last looked at the clock.
    CREATE TABLE state (
        key         TEXT PRIMARY KEY,
        value       TEXT NOT NULL
    );

    -- One row per scheduled occurrence the scheduler has dealt with ("slot:3@2026-12-10T09:00",
    -- "fixed:7"). Claiming an occurrence picks its item once, so every Page gets the same item,
    -- even if the app restarts halfway.
    CREATE TABLE jobs (
        job_key     TEXT PRIMARY KEY,
        source      TEXT NOT NULL CHECK (source IN ('slot', 'fixed')),
        source_id   INTEGER NOT NULL,
        due_at      TEXT NOT NULL,                      -- local wall-clock time
        post_type   TEXT NOT NULL CHECK (post_type IN ({_POST_TYPES})),
        item_id     INTEGER REFERENCES items(id) ON DELETE SET NULL,
        status      TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'done', 'skipped', 'failed')),
        note        TEXT NOT NULL DEFAULT '',
        created_at  TEXT NOT NULL
    );
    CREATE INDEX jobs_active ON jobs(status, due_at);

    CREATE TABLE job_pages (
        job_key     TEXT NOT NULL REFERENCES jobs(job_key) ON DELETE CASCADE,
        page_id     INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
        status      TEXT NOT NULL DEFAULT 'waiting'
                    CHECK (status IN ('waiting', 'posted', 'failed', 'skipped')),
        attempts    INTEGER NOT NULL DEFAULT 0,
        next_try_at TEXT,                               -- local wall-clock time; NULL = now
        fb_post_id  TEXT,
        error       TEXT,
        PRIMARY KEY (job_key, page_id)
    );
    """,
    # version 3: the event log (task 9)
    """
    -- Everything the user is told about: posted, failed, missed, queue empty, reconnect...
    CREATE TABLE events (
        id          INTEGER PRIMARY KEY,
        at          TEXT NOT NULL,                      -- local wall-clock time
        kind        TEXT NOT NULL,
        message     TEXT NOT NULL,
        page_id     INTEGER REFERENCES pages(id) ON DELETE SET NULL,
        job_key     TEXT,
        topic       TEXT,                               -- groups repeats, e.g. "queue:3:photo"
        notified    INTEGER NOT NULL DEFAULT 0,         -- shown as a Windows notification
        seen        INTEGER NOT NULL DEFAULT 0          -- the user has looked at it
    );
    CREATE INDEX events_at ON events(at);
    CREATE INDEX events_topic ON events(kind, topic, notified, at);
    """,
]

SCHEMA_VERSION = len(MIGRATIONS)


class SchemaTooNewError(RuntimeError):
    """The database was written by a newer version of the app."""


def connect(path: Path | str) -> sqlite3.Connection:
    # autocommit with explicit transactions; check_same_thread off because the app hands each
    # thread its own connection, and timeout waits (instead of failing) while another writes
    conn = sqlite3.connect(str(path), isolation_level=None, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    if str(path) != ":memory:":
        # WAL: the window can read while the background scheduler writes
        conn.execute("PRAGMA journal_mode = WAL")
    return conn


def migrate(conn: sqlite3.Connection, migrations: list[str] | None = None) -> int:
    """Bring the database up to the latest schema. Returns the resulting version."""
    migrations = MIGRATIONS if migrations is None else migrations
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    if current > len(migrations):
        raise SchemaTooNewError(
            f"this database is version {current}, but this app only knows up to {len(migrations)}. "
            "Please update IT Posts For You."
        )
    for version in range(current + 1, len(migrations) + 1):
        # executescript would commit implicitly; run statements in one transaction instead
        conn.execute("BEGIN")
        try:
            for stmt in _split_sql(migrations[version - 1]):
                conn.execute(stmt)
            conn.execute(f"PRAGMA user_version = {version}")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    return len(migrations)


def _split_sql(script: str) -> list[str]:
    """Split a script into statements (``;`` inside strings or triggers is handled by SQLite)."""
    text = "".join(ln for ln in script.splitlines(keepends=True) if not ln.strip().startswith("--"))
    stmts, buf = [], ""
    for piece in text.split(";"):
        buf += piece + ";"
        if sqlite3.complete_statement(buf):
            if buf.strip(" \n\t;"):
                stmts.append(buf.strip())
            buf = ""
    buf = buf[:-1]  # drop the ';' added after the final piece
    if buf.strip():
        raise ValueError(f"incomplete SQL statement in migration: {buf.strip()[:60]}")
    return stmts


def open_db(path: Path | str) -> Store:
    conn = connect(path)
    migrate(conn)
    return Store(conn)


# --------------------------------------------------------------------------- records
@dataclass(frozen=True)
class Page:
    id: int
    fb_page_id: str
    name: str
    enabled: bool


@dataclass(frozen=True)
class Item:
    id: int
    kind: ItemKind
    file_path: str | None
    text: str | None
    title: str
    description: str
    queue_id: int | None
    position: int
    used_at: str | None


@dataclass(frozen=True)
class Slot:
    id: int
    name: str
    weekdays: list[str]
    time: str
    post_type: PostType
    queue_id: int
    enabled: bool
    page_ids: list[int]
    created_at: str = ""   # UTC


@dataclass(frozen=True)
class FixedPost:
    id: int
    item_id: int
    post_type: PostType
    run_at: str
    status: str
    page_ids: list[int]


def _item(row: sqlite3.Row) -> Item:
    return Item(
        id=row["id"], kind=ItemKind(row["kind"]), file_path=row["file_path"], text=row["text"],
        title=row["title"], description=row["description"], queue_id=row["queue_id"],
        position=row["position"], used_at=row["used_at"],
    )


# --------------------------------------------------------------------------- store
class Store:
    """Thin, typed access to the database. Later tasks extend it as they need."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def close(self) -> None:
        self.conn.close()

    # pages ------------------------------------------------------------------
    def add_page(self, fb_page_id: str, name: str) -> int:
        return self.conn.execute(
            "INSERT INTO pages (fb_page_id, name, created_at) VALUES (?, ?, ?)",
            (fb_page_id, name, _now()),
        ).lastrowid

    def upsert_page(self, fb_page_id: str, name: str) -> int:
        """Add a page, or refresh the name of one already known. Returns its id."""
        self.conn.execute(
            "INSERT INTO pages (fb_page_id, name, created_at) VALUES (?, ?, ?)"
            " ON CONFLICT (fb_page_id) DO UPDATE SET name = excluded.name",
            (fb_page_id, name, _now()),
        )
        return self.conn.execute("SELECT id FROM pages WHERE fb_page_id = ?", (fb_page_id,)).fetchone()[0]

    def get_page(self, page_id: int) -> Page | None:
        r = self.conn.execute("SELECT * FROM pages WHERE id = ?", (page_id,)).fetchone()
        return Page(r["id"], r["fb_page_id"], r["name"], bool(r["enabled"])) if r else None

    def list_pages(self, enabled_only: bool = False) -> list[Page]:
        sql = "SELECT * FROM pages" + (" WHERE enabled = 1" if enabled_only else "") + " ORDER BY name"
        return [Page(r["id"], r["fb_page_id"], r["name"], bool(r["enabled"])) for r in self.conn.execute(sql)]

    def set_page_enabled(self, page_id: int, enabled: bool) -> None:
        self.conn.execute("UPDATE pages SET enabled = ? WHERE id = ?", (int(enabled), page_id))

    def page_only_uses(self, page_id: int) -> tuple[list[int], list[int]]:
        """Weekly slots and pending one-off posts that post to this Page and no other."""
        slots = [r[0] for r in self.conn.execute(
            "SELECT slot_id FROM slot_pages GROUP BY slot_id HAVING COUNT(*) = 1 AND MAX(page_id) = ?",
            (page_id,))]
        fixed = [r[0] for r in self.conn.execute(
            "SELECT f.id FROM fixed_posts f JOIN fixed_post_pages fp ON fp.fixed_post_id = f.id"
            " WHERE f.status = 'pending' GROUP BY f.id HAVING COUNT(*) = 1 AND MAX(fp.page_id) = ?",
            (page_id,))]
        return slots, fixed

    def remove_page(self, page_id: int) -> None:
        """Forget a Page. Its posting history stays (without the link to the Page); slots and
        one-off posts that posted only to it are switched off / cancelled; others lose it."""
        slots, fixed = self.page_only_uses(page_id)
        with self._tx():
            self.conn.executemany("UPDATE slots SET enabled = 0 WHERE id = ?", [(s,) for s in slots])
            self.conn.executemany("UPDATE fixed_posts SET status = 'cancelled' WHERE id = ?",
                                  [(f,) for f in fixed])
            self.conn.execute("DELETE FROM pages WHERE id = ?", (page_id,))
            self.conn.execute("DELETE FROM state WHERE key = ?", (f"health:{page_id}",))

    # queues and items -------------------------------------------------------
    def add_queue(self, name: str) -> int:
        return self.conn.execute(
            "INSERT INTO queues (name, created_at) VALUES (?, ?)", (name, _now())
        ).lastrowid

    def list_queues(self) -> list[tuple[int, str]]:
        return [(r["id"], r["name"]) for r in self.conn.execute("SELECT id, name FROM queues ORDER BY name")]

    def add_item(
        self,
        kind: ItemKind | str,
        *,
        file_path: str | None = None,
        text: str | None = None,
        title: str = "",
        description: str = "",
        queue_id: int | None = None,
    ) -> int:
        kind = ItemKind(kind)
        position = 0
        if queue_id is not None:  # append to the end of the queue
            position = self.conn.execute(
                "SELECT COALESCE(MAX(position), 0) + 1 FROM items WHERE queue_id = ?", (queue_id,)
            ).fetchone()[0]
        return self.conn.execute(
            "INSERT INTO items (kind, file_path, text, title, description, queue_id, position, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (kind, file_path, text, title, description, queue_id, position, _now()),
        ).lastrowid

    def find_queue(self, name: str) -> int | None:
        row = self.conn.execute(
            "SELECT id FROM queues WHERE name = ? COLLATE NOCASE", (name.strip(),)).fetchone()
        return row[0] if row else None

    def list_items(self, queue_id: int, include_used: bool = False) -> list[Item]:
        sql = "SELECT * FROM items WHERE queue_id = ?" + ("" if include_used else " AND used_at IS NULL")
        return [_item(r) for r in self.conn.execute(sql + " ORDER BY position, id", (queue_id,))]

    def delete_item(self, item_id: int) -> None:
        self.conn.execute("DELETE FROM items WHERE id = ?", (item_id,))

    def rename_queue(self, queue_id: int, name: str) -> None:
        """Raises ValueError if the name is empty or another queue already has it."""
        name = name.strip()
        if not name:
            raise ValueError("Give the queue a name.")
        other = self.find_queue(name)
        if other is not None and other != queue_id:
            raise ValueError(f"There's already a queue called '{name}'.")
        self.conn.execute("UPDATE queues SET name = ? WHERE id = ?", (name, queue_id))

    def queue_slots(self, queue_id: int) -> list[int]:
        """The weekly slots that post from this queue."""
        return [r[0] for r in self.conn.execute("SELECT id FROM slots WHERE queue_id = ?", (queue_id,))]

    def delete_queue(self, queue_id: int) -> list[str]:
        """Delete a queue, its waiting items and the weekly slots that post from it. Already posted
        items stay in the history. Returns the file paths of deleted items (to tidy the library)."""
        with self._tx():
            rows = self.conn.execute(
                "SELECT id, file_path FROM items WHERE queue_id = ? AND used_at IS NULL"
                " AND id NOT IN (SELECT item_id FROM fixed_posts WHERE status = 'pending')"
                " AND id NOT IN (SELECT item_id FROM jobs WHERE status = 'active' AND item_id IS NOT NULL)",
                (queue_id,)).fetchall()
            self.conn.executemany("DELETE FROM items WHERE id = ?", [(r["id"],) for r in rows])
            self.conn.execute("DELETE FROM queues WHERE id = ?", (queue_id,))   # slots go with it
        return [r["file_path"] for r in rows if r["file_path"]]

    def queue_counts(self, queue_id: int) -> dict[ItemKind, int]:
        """Waiting (unused) items per kind."""
        return {ItemKind(r[0]): r[1] for r in self.conn.execute(
            "SELECT kind, COUNT(*) FROM items WHERE queue_id = ? AND used_at IS NULL GROUP BY kind",
            (queue_id,))}

    def used_items(self, queue_id: int, limit: int = 200) -> list[Item]:
        """Already posted items of a queue, most recent first."""
        return [_item(r) for r in self.conn.execute(
            "SELECT * FROM items WHERE queue_id = ? AND used_at IS NOT NULL ORDER BY used_at DESC, id DESC"
            " LIMIT ?", (queue_id, limit))]

    def update_item(self, item_id: int, *, text: str | None = None, title: str | None = None,
                    description: str | None = None) -> None:
        fields = {k: v for k, v in (("text", text), ("title", title), ("description", description))
                  if v is not None}
        if not fields:
            return
        cols = ", ".join(f"{k} = ?" for k in fields)
        self.conn.execute(f"UPDATE items SET {cols} WHERE id = ?", (*fields.values(), item_id))

    def move_item(self, item_id: int, index: int) -> None:
        """Put a waiting item at ``index`` (0 = posted next) among its queue's waiting items."""
        item = self.get_item(item_id)
        if item is None or item.queue_id is None or item.used_at is not None:
            return
        order = [i.id for i in self.list_items(item.queue_id) if i.id != item_id]
        order.insert(max(0, min(index, len(order))), item_id)
        self.set_order(item.queue_id, order)

    def set_order(self, queue_id: int, item_ids: list[int]) -> None:
        """Waiting items in this order (ids not in the queue are ignored; missing ones go last)."""
        waiting = [i.id for i in self.list_items(queue_id)]
        order = [i for i in item_ids if i in waiting] + [i for i in waiting if i not in item_ids]
        with self._tx():
            self.conn.executemany("UPDATE items SET position = ? WHERE id = ?",
                                  [(n, i) for n, i in enumerate(order, 1)])

    def item_busy(self, item_id: int) -> bool:
        """True while an item is being posted or is planned as a one-off post."""
        return self.conn.execute(
            "SELECT 1 FROM jobs WHERE item_id = ? AND status = 'active'"
            " UNION SELECT 1 FROM fixed_posts WHERE item_id = ? AND status = 'pending'",
            (item_id, item_id)).fetchone() is not None

    def file_in_use(self, file_path: str) -> bool:
        row = self.conn.execute("SELECT 1 FROM items WHERE file_path = ?", (file_path,)).fetchone()
        return row is not None

    def get_item(self, item_id: int) -> Item | None:
        row = self.conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return _item(row) if row else None

    def next_item(self, queue_id: int, post_type: PostType | str) -> Item | None:
        """The first unused item in the queue that this post type can publish, or None."""
        kinds = sorted(COMPATIBLE[PostType(post_type)])
        marks = ", ".join("?" * len(kinds))
        row = self.conn.execute(
            f"SELECT * FROM items WHERE queue_id = ? AND used_at IS NULL AND kind IN ({marks})"
            f" AND {_NOT_RESERVED} ORDER BY position, id LIMIT 1",
            (queue_id, *kinds),
        ).fetchone()
        return _item(row) if row else None

    def remaining(self, queue_id: int, post_type: PostType | str) -> int:
        kinds = sorted(COMPATIBLE[PostType(post_type)])
        marks = ", ".join("?" * len(kinds))
        return self.conn.execute(
            f"SELECT COUNT(*) FROM items WHERE queue_id = ? AND used_at IS NULL AND kind IN ({marks})"
            f" AND {_NOT_RESERVED}",
            (queue_id, *kinds),
        ).fetchone()[0]

    def mark_used(self, item_id: int) -> None:
        self.conn.execute("UPDATE items SET used_at = ? WHERE id = ?", (_now(), item_id))

    # recurring slots ---------------------------------------------------------
    def add_slot(
        self,
        weekdays: Iterable[str],
        time: str,
        post_type: PostType | str,
        queue_id: int,
        page_ids: Iterable[int],
        name: str = "",
    ) -> int:
        page_ids = list(page_ids)
        if not page_ids:
            raise ValueError("a slot needs at least one page")
        mask, hhmm, ptype = weekdays_to_mask(weekdays), _check_time(time), PostType(post_type)
        with self._tx():
            slot_id = self.conn.execute(
                "INSERT INTO slots (name, weekdays, time, post_type, queue_id, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (name, mask, hhmm, ptype, queue_id, _now()),
            ).lastrowid
            self.conn.executemany(
                "INSERT INTO slot_pages (slot_id, page_id) VALUES (?, ?)", [(slot_id, p) for p in page_ids]
            )
        return slot_id

    def list_slots(self, enabled_only: bool = False) -> list[Slot]:
        sql = "SELECT * FROM slots" + (" WHERE enabled = 1" if enabled_only else "") + " ORDER BY time, id"
        out = []
        for r in self.conn.execute(sql).fetchall():
            pages = [p[0] for p in self.conn.execute(
                "SELECT page_id FROM slot_pages WHERE slot_id = ? ORDER BY page_id", (r["id"],))]
            out.append(Slot(r["id"], r["name"], mask_to_weekdays(r["weekdays"]), r["time"],
                            PostType(r["post_type"]), r["queue_id"], bool(r["enabled"]), pages,
                            r["created_at"]))
        return out

    def get_slot(self, slot_id: int) -> Slot | None:
        return next((s for s in self.list_slots() if s.id == slot_id), None)

    def update_slot(
        self,
        slot_id: int,
        weekdays: Iterable[str],
        time: str,
        post_type: PostType | str,
        queue_id: int,
        page_ids: Iterable[int],
        name: str = "",
    ) -> None:
        """Change a weekly slot. Times already posted or planned keep their own record."""
        page_ids = list(page_ids)
        if not page_ids:
            raise ValueError("a slot needs at least one page")
        mask, hhmm, ptype = weekdays_to_mask(weekdays), _check_time(time), PostType(post_type)
        with self._tx():
            self.conn.execute(
                "UPDATE slots SET name = ?, weekdays = ?, time = ?, post_type = ?, queue_id = ? WHERE id = ?",
                (name, mask, hhmm, ptype, queue_id, slot_id))
            self.conn.execute("DELETE FROM slot_pages WHERE slot_id = ?", (slot_id,))
            self.conn.executemany(
                "INSERT INTO slot_pages (slot_id, page_id) VALUES (?, ?)", [(slot_id, p) for p in page_ids])

    def set_slot_enabled(self, slot_id: int, enabled: bool) -> None:
        self.conn.execute("UPDATE slots SET enabled = ? WHERE id = ?", (int(enabled), slot_id))

    def delete_slot(self, slot_id: int) -> None:
        self.conn.execute("DELETE FROM slots WHERE id = ?", (slot_id,))

    # fixed (calendar) posts --------------------------------------------------
    def add_fixed_post(
        self, item_id: int, post_type: PostType | str, run_at: datetime | str, page_ids: Iterable[int]
    ) -> int:
        page_ids = list(page_ids)
        if not page_ids:
            raise ValueError("a post needs at least one page")
        ptype = PostType(post_type)
        item = self.get_item(item_id)
        if item is None:
            raise ValueError(f"no item {item_id}")
        if item.kind not in COMPATIBLE[ptype]:
            raise ValueError(f"a {item.kind} item can't be posted as {ptype}")
        when = run_at if isinstance(run_at, datetime) else datetime.fromisoformat(run_at)
        if when.tzinfo is not None:
            raise ValueError("run_at must be local wall-clock time without a timezone")
        with self._tx():
            fid = self.conn.execute(
                "INSERT INTO fixed_posts (item_id, post_type, run_at, created_at) VALUES (?, ?, ?, ?)",
                (item_id, ptype, when.isoformat(timespec="minutes"), _now()),
            ).lastrowid
            self.conn.executemany(
                "INSERT INTO fixed_post_pages (fixed_post_id, page_id) VALUES (?, ?)",
                [(fid, p) for p in page_ids],
            )
        return fid

    def list_fixed_posts(self, status: str | None = "pending") -> list[FixedPost]:
        sql, args = "SELECT * FROM fixed_posts", ()
        if status:
            sql, args = sql + " WHERE status = ?", (status,)
        out = []
        for r in self.conn.execute(sql + " ORDER BY run_at, id", args).fetchall():
            pages = [p[0] for p in self.conn.execute(
                "SELECT page_id FROM fixed_post_pages WHERE fixed_post_id = ? ORDER BY page_id", (r["id"],))]
            out.append(FixedPost(r["id"], r["item_id"], PostType(r["post_type"]), r["run_at"],
                                 r["status"], pages))
        return out

    def get_fixed_post(self, fixed_post_id: int) -> FixedPost | None:
        return next((f for f in self.list_fixed_posts(None) if f.id == fixed_post_id), None)

    def fixed_post_started(self, fixed_post_id: int) -> bool:
        """True once posting has begun (or it was missed): it can no longer be changed."""
        fp = self.get_fixed_post(fixed_post_id)
        return fp is None or fp.status != "pending" or self.job_exists(f"fixed:{fixed_post_id}")

    def update_fixed_post(self, fixed_post_id: int, post_type: PostType | str, run_at: datetime | str,
                          page_ids: Iterable[int]) -> None:
        page_ids = list(page_ids)
        if not page_ids:
            raise ValueError("a post needs at least one page")
        if self.fixed_post_started(fixed_post_id):
            raise ValueError("it is already being posted (or was missed), so it can't be changed")
        ptype = PostType(post_type)
        item = self.get_item(self.get_fixed_post(fixed_post_id).item_id)
        if item is None or item.kind not in COMPATIBLE[ptype]:
            raise ValueError(f"this content can't be posted as {ptype}")
        when = run_at if isinstance(run_at, datetime) else datetime.fromisoformat(run_at)
        if when.tzinfo is not None:
            raise ValueError("run_at must be local wall-clock time without a timezone")
        with self._tx():
            self.conn.execute("UPDATE fixed_posts SET post_type = ?, run_at = ? WHERE id = ?",
                              (ptype, when.isoformat(timespec="minutes"), fixed_post_id))
            self.conn.execute("DELETE FROM fixed_post_pages WHERE fixed_post_id = ?", (fixed_post_id,))
            self.conn.executemany("INSERT INTO fixed_post_pages (fixed_post_id, page_id) VALUES (?, ?)",
                                  [(fixed_post_id, p) for p in page_ids])

    def cancel_fixed_post(self, fixed_post_id: int) -> str | None:
        """Cancel a one-off post that hasn't started. Content made just for it (in no queue) is
        deleted; returns its file path, if any, so the library copy can be tidied up."""
        if self.fixed_post_started(fixed_post_id):
            raise ValueError("it is already being posted (or was missed), so it can't be cancelled")
        fp = self.get_fixed_post(fixed_post_id)
        item = self.get_item(fp.item_id)
        with self._tx():
            self.conn.execute("UPDATE fixed_posts SET status = 'cancelled' WHERE id = ?", (fixed_post_id,))
            if item is not None and item.queue_id is None and item.used_at is None:
                self.conn.execute("DELETE FROM items WHERE id = ?", (item.id,))
                return item.file_path
        return None

    def set_fixed_status(self, fixed_post_id: int, status: str) -> None:
        self.conn.execute("UPDATE fixed_posts SET status = ? WHERE id = ?", (status, fixed_post_id))

    # history -----------------------------------------------------------------
    def record(
        self,
        job_key: str,
        page_id: int | None,
        post_type: PostType | str,
        status: str,
        *,
        item_id: int | None = None,
        fb_post_id: str | None = None,
        error: str | None = None,
        at: datetime | None = None,
    ) -> int:
        """Log one attempt. ``at`` (default: now) is stored in UTC."""
        when = (at.astimezone(UTC) if at else datetime.now(UTC)).isoformat(timespec="seconds")
        return self.conn.execute(
            "INSERT INTO history"
            " (job_key, page_id, item_id, post_type, status, fb_post_id, error, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (job_key, page_id, item_id, PostType(post_type), status, fb_post_id, error, when),
        ).lastrowid

    def posted_since(self, page_id: int, post_type: PostType | str, since: datetime) -> list[datetime]:
        """When this Page got posts of this type since ``since`` (UTC times, oldest first)."""
        rows = self.conn.execute(
            "SELECT created_at FROM history WHERE page_id = ? AND post_type = ? AND status = 'posted'"
            " AND created_at >= ? ORDER BY created_at",
            (page_id, PostType(post_type), since.astimezone(UTC).isoformat(timespec="seconds")),
        )
        return [datetime.fromisoformat(r[0]) for r in rows]

    def already_posted(self, job_key: str, page_id: int) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM history WHERE job_key = ? AND page_id = ? AND status = 'posted'",
            (job_key, page_id),
        ).fetchone() is not None

    def recent_history(self, limit: int = 100) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM history ORDER BY id DESC LIMIT ?", (limit,)).fetchall()

    # state ------------------------------------------------------------------
    def get_state(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def set_state(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO state (key, value) VALUES (?, ?)"
            " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    # scheduler jobs ------------------------------------------------------------
    def job_exists(self, job_key: str) -> bool:
        return self.conn.execute("SELECT 1 FROM jobs WHERE job_key = ?", (job_key,)).fetchone() is not None

    def create_job(self, job_key: str, source: str, source_id: int, due_at: datetime,
                   post_type: PostType | str, item_id: int | None, page_ids: Iterable[int],
                   status: str = "active", note: str = "", skipped_pages: Iterable[int] = (),
                   use_item: bool = False) -> None:
        """Claim an occurrence in one transaction (and mark its queue item used, if use_item)."""
        with self._tx():
            self._insert_job(job_key, source, source_id, due_at, post_type, item_id, page_ids, status, note,
                             skipped_pages, use_item)

    def _insert_job(self, job_key, source, source_id, due_at, post_type, item_id, page_ids, status, note,
                    skipped_pages, use_item) -> None:
        self.conn.execute(
            "INSERT INTO jobs (job_key, source, source_id, due_at, post_type, item_id, status, note,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (job_key, source, source_id, due_at.isoformat(timespec="minutes"), PostType(post_type),
             item_id, status, note, _now()),
        )
        skipped = set(skipped_pages)
        self.conn.executemany(
            "INSERT INTO job_pages (job_key, page_id, status, error) VALUES (?, ?, ?, ?)",
            [(job_key, p, "skipped" if p in skipped else "waiting", "Page is switched off" if p in skipped
              else None) for p in page_ids],
        )
        if use_item and item_id is not None:
            self.conn.execute("UPDATE items SET used_at = ? WHERE id = ?", (_now(), item_id))

    def claim_now(self, job_key: str, source: str, source_id: int, due_at: datetime,
                  post_type: PostType | str, item_id: int, page_ids: Iterable[int],
                  skipped_pages: Iterable[int] = ()) -> None:
        """Claim an occurrence to post at once (the user's "Post now"). Raises ValueError if the
        occurrence was claimed meanwhile, or the item was used or taken by another post."""
        self.conn.execute("BEGIN IMMEDIATE")      # nobody else may write between the check and the claim
        try:
            if self.job_exists(job_key):
                raise ValueError("it has already been posted, skipped or started")
            row = self.conn.execute("SELECT used_at FROM items WHERE id = ?", (item_id,)).fetchone()
            if row is None or row[0] is not None:
                raise ValueError("its content was already posted or deleted")
            if self.conn.execute("SELECT 1 FROM jobs WHERE item_id = ? AND status = 'active'",
                                 (item_id,)).fetchone():
                raise ValueError("its content is being posted right now")
            self._insert_job(job_key, source, source_id, due_at, post_type, item_id, page_ids, "active", "",
                             skipped_pages, True)
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        self.conn.execute("COMMIT")

    def delete_job(self, job_key: str) -> None:
        self.conn.execute("DELETE FROM jobs WHERE job_key = ?", (job_key,))

    def skipped_jobs(self, note: str, after: datetime) -> list[sqlite3.Row]:
        """Skipped occurrences with this note, due after ``after`` (local time), soonest first."""
        return self.conn.execute(
            "SELECT * FROM jobs WHERE status = 'skipped' AND note = ? AND due_at > ? ORDER BY due_at",
            (note, after.isoformat(timespec="minutes"))).fetchall()

    def recent_jobs(self, until: datetime, limit: int = 40) -> list[sqlite3.Row]:
        """Finished, failed and skipped occurrences due by ``until`` (local time), newest first."""
        return self.conn.execute(
            "SELECT * FROM jobs WHERE status != 'active' AND due_at <= ?"
            " ORDER BY due_at DESC, created_at DESC LIMIT ?",
            (until.isoformat(timespec="minutes"), limit)).fetchall()

    def active_jobs(self) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM jobs WHERE status = 'active' ORDER BY due_at, job_key").fetchall()

    def get_job(self, job_key: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM jobs WHERE job_key = ?", (job_key,)).fetchone()

    def job_pages(self, job_key: str) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM job_pages WHERE job_key = ? ORDER BY page_id", (job_key,)).fetchall()

    def update_job_page(self, job_key: str, page_id: int, **fields) -> None:
        cols = ", ".join(f"{k} = ?" for k in fields)
        self.conn.execute(f"UPDATE job_pages SET {cols} WHERE job_key = ? AND page_id = ?",
                          (*fields.values(), job_key, page_id))

    def finish_job(self, job_key: str, status: str, note: str = "") -> None:
        self.conn.execute("UPDATE jobs SET status = ?, note = ? WHERE job_key = ?", (status, note, job_key))

    def post_done(self, job_key: str, page_id: int, post_type: PostType | str, item_id: int | None,
                  fb_post_id: str, at: datetime) -> None:
        """A successful publish: history and the job's Page row change together."""
        with self._tx():
            self.record(job_key, page_id, post_type, "posted", item_id=item_id, fb_post_id=fb_post_id, at=at)
            self.update_job_page(job_key, page_id, status="posted", fb_post_id=fb_post_id, error=None)

    # events ------------------------------------------------------------------
    def add_event(self, at: datetime, kind: str, message: str, *, page_id: int | None = None,
                  job_key: str | None = None, topic: str | None = None, notified: bool = False) -> int:
        return self.conn.execute(
            "INSERT INTO events (at, kind, message, page_id, job_key, topic, notified)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (at.isoformat(timespec="seconds"), str(kind), message, page_id, job_key, topic, int(notified)),
        ).lastrowid

    def last_notified(self, kind: str, topic: str) -> datetime | None:
        row = self.conn.execute(
            "SELECT MAX(at) FROM events WHERE kind = ? AND topic = ? AND notified = 1", (str(kind), topic)
        ).fetchone()
        return datetime.fromisoformat(row[0]) if row and row[0] else None

    def list_events(self, limit: int = 100, *, kinds: Iterable[str] | None = None,
                    unseen_only: bool = False) -> list[sqlite3.Row]:
        """Newest first."""
        sql, args = "SELECT * FROM events WHERE 1 = 1", []
        if kinds is not None:
            kinds = [str(k) for k in kinds]
            sql += f" AND kind IN ({', '.join('?' * len(kinds))})"
            args += kinds
        if unseen_only:
            sql += " AND seen = 0"
        return self.conn.execute(sql + " ORDER BY at DESC, id DESC LIMIT ?", (*args, limit)).fetchall()

    def count_unseen(self, kinds: Iterable[str]) -> int:
        kinds = [str(k) for k in kinds]
        return self.conn.execute(
            f"SELECT COUNT(*) FROM events WHERE seen = 0 AND kind IN ({', '.join('?' * len(kinds))})",
            kinds).fetchone()[0]

    def mark_events_seen(self) -> None:
        self.conn.execute("UPDATE events SET seen = 1 WHERE seen = 0")

    def prune_events(self, before: datetime) -> int:
        return self.conn.execute(
            "DELETE FROM events WHERE at < ?", (before.isoformat(timespec="seconds"),)).rowcount

    # helpers -----------------------------------------------------------------
    def _tx(self):
        return _Transaction(self.conn)


class _Transaction:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def __enter__(self):
        self.conn.execute("BEGIN")
        return self.conn

    def __exit__(self, exc_type, *_):
        self.conn.execute("ROLLBACK" if exc_type else "COMMIT")
        return False
