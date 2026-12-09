import sqlite3
from datetime import datetime

import pytest

from itposts import db
from itposts.db import ItemKind, PostType


@pytest.fixture
def store(tmp_path):
    s = db.open_db(tmp_path / "test.db")
    yield s
    s.close()


@pytest.fixture
def page(store):
    return store.add_page("1001", "My Page")


# ----------------------------------------------------------------- schema / upgrades
def test_new_database_is_at_latest_version(tmp_path):
    s = db.open_db(tmp_path / "a.db")
    assert s.conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    s.close()


def test_reopening_keeps_data_and_does_not_rerun_migrations(tmp_path):
    path = tmp_path / "a.db"
    s = db.open_db(path)
    s.add_page("1", "One")
    s.close()
    s = db.open_db(path)
    assert [p.name for p in s.list_pages()] == ["One"]
    s.close()


def test_upgrade_from_older_version_preserves_data(tmp_path):
    path = tmp_path / "old.db"
    conn = db.connect(path)
    db.migrate(conn, db.MIGRATIONS[:1])  # an "old app" at version 1
    conn.execute("INSERT INTO pages (fb_page_id, name, created_at) VALUES ('9', 'Old', 'x')")
    v2 = "ALTER TABLE pages ADD COLUMN category TEXT NOT NULL DEFAULT '';"
    assert db.migrate(conn, [*db.MIGRATIONS[:1], v2]) == 2
    row = conn.execute("SELECT name, category FROM pages").fetchone()
    assert (row["name"], row["category"]) == ("Old", "")
    conn.close()


def test_failed_migration_rolls_back(tmp_path):
    conn = db.connect(tmp_path / "x.db")
    db.migrate(conn, db.MIGRATIONS[:1])
    bad = "CREATE TABLE extra (id INTEGER); INSERT INTO no_such_table VALUES (1);"
    with pytest.raises(sqlite3.OperationalError):
        db.migrate(conn, [*db.MIGRATIONS[:1], bad])
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
    assert conn.execute("SELECT name FROM sqlite_master WHERE name = 'extra'").fetchone() is None
    conn.close()


def test_database_from_newer_app_is_refused(tmp_path):
    conn = db.connect(tmp_path / "new.db")
    conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION + 1}")
    with pytest.raises(db.SchemaTooNewError):
        db.migrate(conn)
    conn.close()


# ----------------------------------------------------------------- pages
def test_pages(store):
    a = store.add_page("1", "Bravo")
    store.add_page("2", "Alpha")
    assert [p.name for p in store.list_pages()] == ["Alpha", "Bravo"]
    store.set_page_enabled(a, False)
    assert [p.name for p in store.list_pages(enabled_only=True)] == ["Alpha"]
    with pytest.raises(sqlite3.IntegrityError):
        store.add_page("1", "Duplicate id")


# ----------------------------------------------------------------- queues and items
def test_queue_order_and_consumption(store):
    q = store.add_queue("Morning")
    first = store.add_item(ItemKind.IMAGE, file_path="a.jpg", queue_id=q)
    second = store.add_item(ItemKind.IMAGE, file_path="b.jpg", queue_id=q, title="T", description="D")
    assert store.next_item(q, PostType.PHOTO).id == first
    assert store.remaining(q, PostType.PHOTO) == 2
    store.mark_used(first)
    nxt = store.next_item(q, PostType.PHOTO)
    assert (nxt.id, nxt.title, nxt.description) == (second, "T", "D")
    store.mark_used(second)
    assert store.next_item(q, PostType.PHOTO) is None  # empty → scheduler will notify
    assert store.remaining(q, PostType.PHOTO) == 0


def test_next_item_skips_kinds_the_post_type_cannot_use(store):
    q = store.add_queue("Mixed")
    store.add_item(ItemKind.VIDEO, file_path="v.mp4", queue_id=q)
    quote = store.add_item(ItemKind.QUOTE, text="Keep going.", queue_id=q)
    assert store.next_item(q, PostType.PHOTO).id == quote  # quote card is a photo
    assert store.next_item(q, PostType.REEL).kind == ItemKind.VIDEO
    assert store.next_item(q, PostType.TEXT) is None


def test_item_constraints(store):
    with pytest.raises(sqlite3.IntegrityError):
        store.add_item(ItemKind.IMAGE)  # needs a file
    with pytest.raises(sqlite3.IntegrityError):
        store.add_item(ItemKind.TEXT)  # needs text
    with pytest.raises(ValueError):
        store.add_item("gif", file_path="x.gif")


def test_deleting_a_queue_keeps_its_items(store):
    q = store.add_queue("Temp")
    item = store.add_item(ItemKind.TEXT, text="hello", queue_id=q)
    store.conn.execute("DELETE FROM queues WHERE id = ?", (q,))
    assert store.get_item(item).queue_id is None


# ----------------------------------------------------------------- slots
def test_weekday_mask_roundtrip():
    assert db.mask_to_weekdays(db.weekdays_to_mask(["Monday", "wed", "SUN"])) == ["mon", "wed", "sun"]
    with pytest.raises(ValueError):
        db.weekdays_to_mask(["funday"])
    with pytest.raises(ValueError):
        db.weekdays_to_mask([])


def test_slots_with_several_pages(store, page):
    other = store.add_page("1002", "Second Page")
    q = store.add_queue("Reels")
    sid = store.add_slot(["mon", "fri"], "9:05", PostType.REEL, q, [page, other], name="Morning reel")
    (slot,) = store.list_slots()
    assert slot.id == sid
    assert (slot.weekdays, slot.time, slot.post_type) == (["mon", "fri"], "09:05", PostType.REEL)
    assert slot.page_ids == sorted([page, other])
    store.set_slot_enabled(sid, False)
    assert store.list_slots(enabled_only=True) == []
    store.delete_slot(sid)
    assert store.conn.execute("SELECT COUNT(*) FROM slot_pages").fetchone()[0] == 0


@pytest.mark.parametrize("bad_time", ["25:00", "9", "09:60", "noon"])
def test_slot_rejects_bad_time(store, page, bad_time):
    q = store.add_queue("Q")
    with pytest.raises(ValueError):
        store.add_slot(["mon"], bad_time, PostType.PHOTO, q, [page])


def test_slot_needs_a_page_and_valid_type(store):
    q = store.add_queue("Q")
    with pytest.raises(ValueError):
        store.add_slot(["mon"], "10:00", PostType.PHOTO, q, [])
    with pytest.raises(ValueError):
        store.add_slot(["mon"], "10:00", "carousel", q, [1])


def test_slot_creation_is_atomic(store):
    q = store.add_queue("Q")
    with pytest.raises(sqlite3.IntegrityError):
        store.add_slot(["mon"], "10:00", PostType.PHOTO, q, [999])  # no such page
    assert store.list_slots() == []


# ----------------------------------------------------------------- fixed posts
def test_fixed_posts(store, page):
    item = store.add_item(ItemKind.VIDEO, file_path="v.mp4")
    fid = store.add_fixed_post(item, PostType.VIDEO, datetime(2026, 12, 24, 18, 0), [page])
    (fp,) = store.list_fixed_posts()
    assert (fp.id, fp.run_at, fp.page_ids) == (fid, "2026-12-24T18:00", [page])
    store.set_fixed_status(fid, "done")
    assert store.list_fixed_posts() == []
    assert len(store.list_fixed_posts(status=None)) == 1


def test_fixed_post_validation(store, page):
    text = store.add_item(ItemKind.TEXT, text="hi")
    with pytest.raises(ValueError, match="can't be posted"):
        store.add_fixed_post(text, PostType.REEL, "2026-12-24T18:00", [page])
    with pytest.raises(ValueError, match="timezone"):
        store.add_fixed_post(text, PostType.TEXT, "2026-12-24T18:00+09:00", [page])
    with pytest.raises(ValueError):
        store.add_fixed_post(12345, PostType.TEXT, "2026-12-24T18:00", [page])


# ----------------------------------------------------------------- history
def test_history_blocks_double_posting(store, page):
    key = "slot:1@2026-12-10T09:00"
    store.record(key, page, PostType.PHOTO, "failed", error="timeout")
    assert not store.already_posted(key, page)  # a failure may be retried
    store.record(key, page, PostType.PHOTO, "posted", fb_post_id="1001_55")
    assert store.already_posted(key, page)
    with pytest.raises(sqlite3.IntegrityError):
        store.record(key, page, PostType.PHOTO, "posted")  # the database itself refuses a second post
    rows = store.recent_history()
    assert [r["status"] for r in rows] == ["posted", "failed"]


def test_upgrade_from_version_1_keeps_data(tmp_path):
    path = tmp_path / "old.db"
    conn = db.connect(path)
    db.migrate(conn, db.MIGRATIONS[:1])
    db.Store(conn).add_page("1", "Old Page")
    conn.close()
    s = db.open_db(path)
    assert s.conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION >= 2
    assert [p.name for p in s.list_pages()] == ["Old Page"]
    s.set_state("k", "v")
    assert s.get_state("k") == "v"
