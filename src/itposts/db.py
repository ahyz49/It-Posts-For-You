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
]

SCHEMA_VERSION = len(MIGRATIONS)


class SchemaTooNewError(RuntimeError):
    """The database was written by a newer version of the app."""


def connect(path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), isolation_level=None)  # autocommit; explicit transactions
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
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

    def get_item(self, item_id: int) -> Item | None:
        row = self.conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return _item(row) if row else None

    def next_item(self, queue_id: int, post_type: PostType | str) -> Item | None:
        """The first unused item in the queue that this post type can publish, or None."""
        kinds = sorted(COMPATIBLE[PostType(post_type)])
        marks = ", ".join("?" * len(kinds))
        row = self.conn.execute(
            f"SELECT * FROM items WHERE queue_id = ? AND used_at IS NULL AND kind IN ({marks})"
            " ORDER BY position, id LIMIT 1",
            (queue_id, *kinds),
        ).fetchone()
        return _item(row) if row else None

    def remaining(self, queue_id: int, post_type: PostType | str) -> int:
        kinds = sorted(COMPATIBLE[PostType(post_type)])
        marks = ", ".join("?" * len(kinds))
        return self.conn.execute(
            f"SELECT COUNT(*) FROM items WHERE queue_id = ? AND used_at IS NULL AND kind IN ({marks})",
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
                            PostType(r["post_type"]), r["queue_id"], bool(r["enabled"]), pages))
        return out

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
    ) -> int:
        return self.conn.execute(
            "INSERT INTO history"
            " (job_key, page_id, item_id, post_type, status, fb_post_id, error, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (job_key, page_id, item_id, PostType(post_type), status, fb_post_id, error, _now()),
        ).lastrowid

    def already_posted(self, job_key: str, page_id: int) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM history WHERE job_key = ? AND page_id = ? AND status = 'posted'",
            (job_key, page_id),
        ).fetchone() is not None

    def recent_history(self, limit: int = 100) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM history ORDER BY id DESC LIMIT ?", (limit,)).fetchall()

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
