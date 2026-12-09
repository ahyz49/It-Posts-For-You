"""Command-line screens for content, schedule and running (until the desktop app replaces them)."""

from __future__ import annotations

import hashlib
import shutil
import sys
import time as clock
from datetime import datetime, timedelta
from pathlib import Path

from itposts import paths
from itposts.cards import Brand
from itposts.db import COMPATIBLE, WEEKDAYS, ItemKind, PostType
from itposts.events import Event, EventStream
from itposts.facebook.connect import ConnectError
from itposts.facebook.graph import GraphClient
from itposts.facebook.publish import FacebookPublisher
from itposts.media import VIDEO_SUFFIXES, is_video
from itposts.notify import windows_notifier
from itposts.planner import plan_ahead
from itposts.runlock import AlreadyRunning, RunLock
from itposts.scheduler import Scheduler

PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif"}


class UsageError(Exception):
    """A mistake in what was typed; the message says how to fix it."""


# ------------------------------------------------------------------ shared helpers

def find_page(store, wanted: str):
    pages = store.list_pages()
    for p in pages:
        if wanted in (p.fb_page_id, str(p.id)) or p.name.casefold() == wanted.casefold():
            return p
    names = ", ".join(p.name for p in pages) or "none yet; run  itposts connect"
    raise ConnectError(f"No connected Page called '{wanted}'. Connected Pages: {names}.")


def backgrounds() -> list[Path]:
    return sorted(p for p in paths.backgrounds_dir().iterdir() if p.is_file())


def library_copy(src: Path) -> Path:
    """Copy a file into the app's own library, so moving or deleting the original can't break a
    scheduled post. The same file added twice is stored once."""
    src = src.expanduser().resolve()
    if not src.is_file():
        raise UsageError(f"The file is missing: {src}")
    suffix = src.suffix.lower()
    if suffix not in PHOTO_SUFFIXES | VIDEO_SUFFIXES:
        raise UsageError(f"{src.name} isn't a photo or video this app knows.")
    h = hashlib.sha1()
    with open(src, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    lib = paths.media_dir() / "library"
    lib.mkdir(parents=True, exist_ok=True)
    dest = lib / f"{src.stem[:40]}-{h.hexdigest()[:10]}{suffix}"
    if not dest.exists():
        shutil.copy2(src, dest)
    return dest


def _kind(path: Path) -> ItemKind:
    return ItemKind.VIDEO if is_video(path) else ItemKind.IMAGE


def _queue_id(store, name: str, create: bool = False) -> int:
    if not name.strip():
        raise UsageError("Give the queue a name.")
    qid = store.find_queue(name)
    if qid is None and create:
        qid = store.add_queue(name.strip())
        print(f"Made a new queue '{name.strip()}'.")
    if qid is None:
        known = ", ".join(n for _, n in store.list_queues()) or "none yet"
        raise UsageError(f"There's no queue called '{name}'. Queues: {known}.")
    return qid


def _counts(store, qid: int) -> str:
    items = store.list_items(qid)
    if not items:
        return "empty"
    by = {}
    for i in items:
        by[i.kind] = by.get(i.kind, 0) + 1
    return ", ".join(f"{n} {k}" for k, n in sorted(by.items()))


# ------------------------------------------------------------------ queue / add

def cmd_queue(store, args) -> int:
    if args.action == "add":
        if store.find_queue(args.name) is not None:
            raise UsageError(f"A queue called '{args.name}' already exists.")
        _queue_id(store, args.name, create=True)
        return 0
    if args.action == "list":
        queues = store.list_queues()
        if not queues:
            print('No queues yet. Make one:  itposts queue add "Motivation"')
        for qid, name in queues:
            print(f"{name}: {_counts(store, qid)} waiting")
        return 0
    qid = _queue_id(store, args.name)
    items = store.list_items(qid)
    print(f"Queue '{args.name}', next first ({len(items)} waiting):")
    for n, it in enumerate(items, 1):
        what = it.text if it.kind in (ItemKind.TEXT, ItemKind.QUOTE) else Path(it.file_path).name
        what = " ".join((what or "").split())
        extra = f"  [title: {it.title}]" if it.title else ""
        print(f"  {n:>3}. {it.kind:<5} {what[:70]}{extra}")
    return 0


def cmd_add(store, args) -> int:
    qid = _queue_id(store, args.queue, create=True)
    files = list(args.file)
    if args.folder:
        folder = args.folder.expanduser().resolve()
        if not folder.is_dir():
            raise UsageError(f"There's no folder {folder}")
        files += sorted((p for p in folder.iterdir()
                         if p.is_file() and p.suffix.lower() in PHOTO_SUFFIXES | VIDEO_SUFFIXES),
                        key=lambda p: p.name.lower())
    if not (files or args.text or args.quote):
        raise UsageError("Nothing to add: give --file, --folder, --text or --quote.")
    added = 0
    for f in files:
        dest = library_copy(f)
        store.add_item(_kind(dest), file_path=str(dest), title=args.title, description=args.description,
                       queue_id=qid)
        added += 1
    for t in args.text:
        store.add_item(ItemKind.TEXT, text=t, title=args.title, description=args.description, queue_id=qid)
        added += 1
    for q in args.quote:
        store.add_item(ItemKind.QUOTE, text=q, title=args.title, description=args.description, queue_id=qid)
        added += 1
    print(f"Added {added} to '{args.queue}'. Now waiting: {_counts(store, qid)}.")
    return 0


# ------------------------------------------------------------------ slots / one-off posts

def _days(raw: str | None) -> list[str]:
    if not raw:
        raise UsageError("Say which days, e.g.  --days mon,wed,fri  or  --days every")
    if raw.strip().lower() in ("every", "daily", "all"):
        return list(WEEKDAYS)
    return [d for d in raw.replace(" ", "").split(",") if d]


def cmd_slot(store, args) -> int:
    if args.action == "list":
        slots = store.list_slots()
        if not slots:
            print("No weekly times yet. Add one:  itposts slot add --days mon,wed,fri --time 09:00 "
                  '--type photo --queue "Motivation" --page "My Page"')
        queues = dict(store.list_queues())
        pages = {p.id: p.name for p in store.list_pages()}
        for s in slots:
            days = "every day" if len(s.weekdays) == 7 else ",".join(s.weekdays)
            on = "" if s.enabled else "  [off]"
            print(f"#{s.id}  {days} {s.time}  {s.post_type} from '{queues.get(s.queue_id, '?')}' to "
                  f"{', '.join(pages.get(p, '?') for p in s.page_ids)}{'  ' + s.name if s.name else ''}{on}")
        return 0
    if args.action == "remove":
        if args.id is None or all(s.id != args.id for s in store.list_slots()):
            raise UsageError("Give the slot number from  itposts slot list")
        store.delete_slot(args.id)
        print(f"Removed slot #{args.id}.")
        return 0
    missing = [n for n, v in (("--time", args.time), ("--type", args.type), ("--queue", args.queue)) if not v]
    if missing or not args.page:
        raise UsageError(f"slot add needs {', '.join(missing + ([] if args.page else ['--page']))}.")
    qid = _queue_id(store, args.queue)
    page_ids = [find_page(store, p).id for p in args.page]
    try:
        sid = store.add_slot(_days(args.days), args.time, args.type, qid, page_ids, args.name)
    except ValueError as e:
        raise UsageError(str(e)) from None
    usable = store.remaining(qid, args.type)
    kinds = "/".join(sorted(COMPATIBLE[PostType(args.type)]))
    print(f"Added slot #{sid}. The queue '{args.queue}' has {usable} item(s) a {args.type} can use "
          f"({kinds}).")
    return 0


def cmd_schedule(store, args) -> int:
    try:
        when = datetime.fromisoformat(args.at.strip().replace(" ", "T"))
    except ValueError:
        raise UsageError('Write the time like  --at "2026-12-24 18:00"') from None
    if when.tzinfo is not None:
        raise UsageError("Leave out the time zone: it's your PC's local time.")
    if when <= datetime.now():
        raise UsageError(f"{when:%d %b %Y %H:%M} has already passed.")
    page_ids = [find_page(store, p).id for p in args.page]
    words = {"title": args.title, "description": args.description}
    if args.file:
        dest = library_copy(args.file)
        item = store.add_item(_kind(dest), file_path=str(dest), **words)
    elif args.quote:
        item = store.add_item(ItemKind.QUOTE, text=args.quote, **words)
    elif args.text:
        item = store.add_item(ItemKind.TEXT, text=args.text, **words)
    else:
        raise UsageError("Give --file, --text or --quote.")
    try:
        fid = store.add_fixed_post(item, args.type, when, page_ids)
    except ValueError as e:
        store.delete_item(item)
        raise UsageError(str(e)) from None
    print(f"Planned one-off post #{fid}: {args.type} on {when:%a %d %b %Y %H:%M}.")
    return 0


# ------------------------------------------------------------------ dry-run / run

def print_plan(store, start: datetime, days: int, limit: int | None = None) -> int:
    plans = plan_ahead(store, start, start + timedelta(days=days))
    if not plans:
        print("Nothing planned. Add a weekly time with  itposts slot add  "
              "or a one-off with  itposts schedule")
        return 0
    for p in plans[:limit]:
        flag = "!" if p.notes else " "
        print(f"{p.at:%a %d %b %H:%M} {flag} {p.post_type:<5} to {', '.join(p.pages) or '(no Page)'}: "
              f"{p.content}   [{p.label}]")
        for n in p.notes:
            print(f"                    ! {n}")
    return len(plans)


def cmd_dry_run(store, args) -> int:
    start = datetime.now().replace(second=0, microsecond=0)
    print(f"What would be posted in the next {args.days} days (nothing is posted):")
    print_plan(store, start, max(1, args.days))
    return 0


def _print_event(e: Event) -> None:
    print(f"{e.at:%H:%M} {'!' if e.needs_attention else ' '} {e.title}: {e.message}", flush=True)


def build_scheduler(store, vault, publisher=None) -> Scheduler:
    """The real scheduler, as ``itposts run`` and the desktop app use it."""

    def options() -> dict:
        return {"brand": Brand.from_settings(paths.Settings.load()), "backgrounds": backgrounds()}

    return Scheduler(store, vault, publisher or FacebookPublisher(GraphClient()),
                     paths.media_dir() / "work", prepare_options=options)


def cmd_run(store, vault, args, *, publisher=None, sleep=clock.sleep) -> int:
    try:
        lock = RunLock(paths.run_lock_path()).__enter__()
    except AlreadyRunning as e:
        print(e, file=sys.stderr)
        return 1
    try:
        stream = EventStream(store, notify=None if args.no_notify else windows_notifier)
        stream.subscribe(_print_event)

        sched = build_scheduler(store, vault, publisher)
        if not args.once:
            print("IT Posts For You is running. Leave this window open (minimise it if you like).")
            print("Press Ctrl+C to stop. Coming up:")
            print_plan(store, datetime.now().replace(second=0, microsecond=0), 7, limit=5)
            print(flush=True)
        pruned_on = None
        while True:
            stream.emit(sched.tick())
            today = datetime.now().date()
            if pruned_on != today:
                stream.prune(datetime.now())
                pruned_on = today
            if args.once:
                return 0
            sleep(max(5, args.every))
    finally:
        lock.__exit__(None, None, None)
