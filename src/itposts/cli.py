"""Command-line entry point.

Available now:
  itposts connect   connect Facebook Pages (asks for App ID, App Secret and a token)
  itposts pages     list connected Pages
  itposts check     check every Page connection
  itposts post-now  publish one post right away (for testing); fixes the file first
  itposts fix       fix a photo or video for a post type and save the result next to it
  itposts quote     make a quote card (feed + Story) to look at
  itposts brand     show or set the quote-card branding (monogram, name, watermark)
  itposts log       show the activity log (what was posted, what needs your attention)
Content and schedule (until the desktop app):
  itposts queue     add / list / show content queues
  itposts add       add photos, videos, text or quotes to a queue
  itposts slot      add / list / remove weekly posting times
  itposts schedule  plan one post at a set date and time
  itposts dry-run   show what would be posted in the next days, without posting
  itposts run       post on schedule (keep the window open)
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
import uuid
from datetime import datetime
from getpass import getpass
from pathlib import Path

from itposts import APP_NAME, __version__, cli_plan, paths
from itposts.cards import Brand, quote_seed, render_quote
from itposts.cli_plan import UsageError, backgrounds, find_page
from itposts.db import PostType, open_db
from itposts.events import ATTENTION, TITLES, Event, EventKind, EventStream
from itposts.facebook.connect import REQUIRED_SCOPES, ConnectError, check_pages, connect
from itposts.facebook.graph import GraphClient
from itposts.facebook.publish import FacebookPublisher
from itposts.log import setup_logging
from itposts.media import MediaError
from itposts.platform import PublishError
from itposts.prepare import prepare
from itposts.secret_input import ask_secret, clean, is_app_secret, is_user_token
from itposts.vault import Vault, VaultUnavailableError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="itposts", description=f"{APP_NAME} command line")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("connect", help="connect Facebook Pages")
    sub.add_parser("pages", help="list connected Pages")
    sub.add_parser("check", help="check every Page connection")
    pn = sub.add_parser("post-now", help="publish one post right away (for testing)")
    pn.add_argument("--page", required=True, help="Page name or Page id")
    pn.add_argument("--type", required=True, choices=[t.value for t in PostType])
    pn.add_argument("--file", type=Path, help="photo or video (every type except text)")
    pn.add_argument("--quote", default="", help="make a quote card from this text (photo or story)")
    pn.add_argument("--text", default="", help="the post text (text posts)")
    pn.add_argument("--title", default="")
    pn.add_argument("--description", default="")
    pn.add_argument("--no-fix", action="store_true", help="send the file exactly as it is")
    fx = sub.add_parser("fix", help="fix a photo or video for a post type (saved next to the original)")
    fx.add_argument("--type", required=True, choices=[t.value for t in PostType if t != PostType.TEXT])
    fx.add_argument("--file", required=True, type=Path)
    fx.add_argument("--title", default="", help="Stories: drawn on the picture or video")
    fx.add_argument("--description", default="", help="Stories: drawn on the picture or video")
    qt = sub.add_parser("quote", help="make a quote card (feed and Story) to look at; nothing is posted")
    qt.add_argument("--text", required=True)
    qt.add_argument("--out", type=Path, default=Path("."), help="folder to save in (default: here)")
    # --- content and schedule (until the desktop app has screens for these)
    qu = sub.add_parser("queue", help="content queues: add, list, show")
    qu.add_argument("action", choices=["add", "list", "show"])
    qu.add_argument("name", nargs="?", default="")
    ad = sub.add_parser("add", help="add photos, videos, text or quotes to a queue")
    ad.add_argument("--queue", required=True)
    ad.add_argument("--file", type=Path, action="append", default=[], help="a photo or video (repeatable)")
    ad.add_argument("--folder", type=Path, help="every photo and video in this folder, by name")
    ad.add_argument("--text", action="append", default=[], help="a text post (repeatable)")
    ad.add_argument("--quote", action="append", default=[], help="a quote for a quote card (repeatable)")
    ad.add_argument("--title", default="")
    ad.add_argument("--description", default="")
    sl = sub.add_parser("slot", help="weekly posting times: add, list, remove")
    sl.add_argument("action", choices=["add", "list", "remove"])
    sl.add_argument("id", nargs="?", type=int, help="slot number (remove)")
    sl.add_argument("--days", help="e.g. mon,wed,fri  or  every")
    sl.add_argument("--time", help="24-hour time, e.g. 09:00")
    sl.add_argument("--type", choices=[t.value for t in PostType])
    sl.add_argument("--queue")
    sl.add_argument("--page", action="append", default=[], help="Page name (repeatable)")
    sl.add_argument("--name", default="")
    sc = sub.add_parser("schedule", help="one post at a set date and time")
    sc.add_argument("--at", required=True, help='e.g. "2026-12-24 18:00"')
    sc.add_argument("--type", required=True, choices=[t.value for t in PostType])
    sc.add_argument("--page", action="append", required=True, help="Page name (repeatable)")
    sc.add_argument("--file", type=Path)
    sc.add_argument("--text", default="")
    sc.add_argument("--quote", default="")
    sc.add_argument("--title", default="")
    sc.add_argument("--description", default="")
    dr = sub.add_parser("dry-run", help="show what would be posted, without posting")
    dr.add_argument("--days", type=int, default=7)
    rn = sub.add_parser("run", help="post on schedule (keep the window open; Ctrl+C stops)")
    rn.add_argument("--once", action="store_true", help="check once and stop")
    rn.add_argument("--every", type=int, default=30, help="seconds between checks (default 30)")
    rn.add_argument("--no-notify", action="store_true", help="no Windows notifications")
    lg = sub.add_parser("log", help="show the activity log, newest first")
    lg.add_argument("--limit", type=int, default=30, help="how many entries (default 30)")
    lg.add_argument("--attention", action="store_true", help="only things that need you")
    br = sub.add_parser("brand", help="show or set the quote-card branding")
    br.add_argument("--monogram", help="1-3 letters in the gold ring at the top ('' for none)")
    br.add_argument("--name", help="shown under the monogram ('' for none)")
    br.add_argument("--watermark", help="small line near the bottom ('' for none)")
    return parser


def _choose(pages):
    print("\nPages you manage:")
    for i, p in enumerate(pages, 1):
        print(f"  {i}. {p.name}  (id {p.id})")
    raw = input("Which to connect? Numbers separated by commas, or Enter for all: ").strip()
    if not raw:
        return pages
    picked = []
    for part in raw.replace(" ", "").split(","):
        if not part.isdigit() or not 1 <= int(part) <= len(pages):
            raise ConnectError(f"'{part}' is not one of the numbers shown.")
        picked.append(pages[int(part) - 1])
    return picked


def cmd_connect(store, vault, settings) -> int:
    print("Connect Facebook Pages. You need your app's App ID and App Secret, and a User token")
    print(f"from Graph API Explorer with: {', '.join(REQUIRED_SCOPES)}.")
    print("For the App Secret and the token: copy it, then just press Enter at the prompt.")
    print("The tool reads what you copied. Nothing is shown on screen.\n")
    app_id = clean(input(f"App ID [{settings.fb_app_id}]: ")) or settings.fb_app_id
    try:
        app_secret = ask_secret(
            "App Secret", is_app_secret,
            "It should be 32 letters and digits: App settings → Basic → App Secret → Show, then copy.",
            prompt=getpass,
        )
        token = ask_secret(
            "User token", is_user_token,
            "It should start with EAA: copy the whole Access Token from Graph API Explorer.",
            prompt=getpass,
        )
    except ValueError as e:
        raise ConnectError(str(e)) from None
    pages = connect(GraphClient(), store, vault, app_id, app_secret, token, choose=_choose)
    settings.fb_app_id = app_id
    settings.save()
    print(f"\nConnected: {', '.join(p.name for p in pages)}. Run  itposts check  to test them.")
    return 0


def cmd_pages(store) -> int:
    pages = store.list_pages()
    if not pages:
        print("No Pages connected yet. Run  itposts connect")
    for p in pages:
        print(f"{p.name}  (id {p.fb_page_id}){'' if p.enabled else '  [off]'}")
    return 0


def cmd_check(store, vault, settings) -> int:
    results = check_pages(GraphClient(), store, vault, settings.fb_app_id)
    if not results:
        print("No Pages connected yet. Run  itposts connect")
        return 1
    for h in results:
        print(f"{'OK     ' if h.ok else 'PROBLEM'}  {h.page.name}")
        for m in h.problems:
            print(f"         ✗ {m}")
        for m in h.warnings:
            print(f"         ! {m}")
    return 0 if all(h.ok for h in results) else 1


def _print_changes(name: str, changes: list[str]) -> None:
    if changes:
        print(f"Fixed {name} for Facebook:")
        for c in changes:
            print(f"  - {c}")


def _emit(store, kind: EventKind, message: str, page_id: int, job_key: str) -> None:
    EventStream(store).emit([Event(kind, message, datetime.now().replace(microsecond=0), page_id, job_key)])


def cmd_log(store, args) -> int:
    kinds = sorted(ATTENTION) if args.attention else None
    rows = store.list_events(max(1, args.limit), kinds=kinds)
    if not rows:
        print("Nothing yet." if not args.attention else "Nothing needs your attention.")
        return 0
    for r in reversed(rows):   # oldest first, so the newest ends up next to the prompt
        at = datetime.fromisoformat(r["at"])
        flag = "!" if r["kind"] in ATTENTION else " "
        title = TITLES.get(r["kind"], r["kind"])
        print(f"{at:%a %d %b %H:%M} {flag} {title:<20} {r['message']}")
    store.mark_events_seen()
    return 0


def cmd_post_now(store, vault, settings, args) -> int:
    page = find_page(store, args.page)
    token = vault.get_page_token(page.fb_page_id)
    if not token:
        raise ConnectError(f"No saved connection for {page.name}. Run  itposts connect  again.")
    post_type = PostType(args.type)
    job_key = f"manual:{uuid.uuid4().hex}"
    with tempfile.TemporaryDirectory(prefix="itposts-") as tmp:
        file = args.file.expanduser().resolve() if args.file else None
        try:
            ready = prepare(post_type, Path(tmp), file=file, text=args.text, quote=args.quote,
                            title=args.title, description=args.description,
                            brand=Brand.from_settings(settings), backgrounds=backgrounds(),
                            fix_media=not args.no_fix)
        except (MediaError, ValueError) as e:
            store.record(job_key, page.id, post_type, "failed", error=str(e))
            _emit(store, EventKind.FAILED, f"Couldn't post the {post_type} to {page.name}: {e}",
                  page.id, job_key)
            print(f"Not published: {e}", file=sys.stderr)
            return 1
        _print_changes(file.name if file else "the post", ready.changes)
        post = ready.request
        print(f"Publishing a {post.post_type} to {page.name}... (videos can take a few minutes)")
        try:
            result = FacebookPublisher(GraphClient()).publish(page.fb_page_id, token, post)
        except PublishError as e:
            store.record(job_key, page.id, post.post_type, "failed", error=e.message)
            kind = EventKind.RECONNECT if e.reconnect else EventKind.FAILED
            _emit(store, kind, f"Couldn't post the {post_type} to {page.name}: {e.message}", page.id, job_key)
            print(f"Not published: {e.message}", file=sys.stderr)
            return 1
    store.record(job_key, page.id, post.post_type, "posted", fb_post_id=result.post_id)
    _emit(store, EventKind.POSTED, f"Posted the {post_type} to {page.name} (post now).", page.id, job_key)
    print(f"Published. Post id {result.post_id}")
    if result.url:
        print(f"See it at {result.url}")
    return 0


def cmd_fix(args) -> int:
    src = args.file.expanduser().resolve()
    post_type = PostType(args.type)
    print(f"Checking {src.name} for a {post_type}... (videos can take a minute)")
    try:
        with tempfile.TemporaryDirectory(prefix="itposts-") as tmp:
            ready = prepare(post_type, Path(tmp), file=src, title=args.title, description=args.description)
            if not ready.changes:
                print("Nothing to fix: Facebook will accept it as it is.")
                return 0
            out = ready.request.file
            dest = src.with_name(f"{src.stem}-{post_type}-fixed{out.suffix}")
            shutil.move(out, dest)
    except MediaError as e:
        print(f"Couldn't fix it: {e}", file=sys.stderr)
        return 1
    _print_changes(src.name, ready.changes)
    print(f"Saved as {dest}")
    return 0


def cmd_quote(settings, args) -> int:
    brand = Brand.from_settings(settings)
    out = args.out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    try:
        for story, name in ((False, "quote-feed.jpg"), (True, "quote-story.jpg")):
            img = render_quote(args.text, story=story, brand=brand, backgrounds=backgrounds(),
                               index=quote_seed(args.text))
            img.save(out / name, "JPEG", quality=92, optimize=True)
            print(f"Saved {out / name}  ({img.width}x{img.height})")
    except ValueError as e:
        print(f"{e}", file=sys.stderr)
        return 1
    return 0


def cmd_brand(settings, args) -> int:
    changed = False
    fields = (("monogram", "brand_monogram"), ("name", "brand_name"), ("watermark", "brand_watermark"))
    for arg, attr in fields:
        value = getattr(args, arg)
        if value is not None:
            setattr(settings, attr, value.strip()[:3] if arg == "monogram" else value.strip())
            changed = True
    if changed:
        settings.save()
        print("Saved.")
    print(f"Monogram:  {settings.brand_monogram or '(none)'}")
    print(f"Name:      {settings.brand_name or '(none)'}")
    print(f"Watermark: {settings.brand_watermark or '(none)'}")
    print(f"Background photos: put them in {paths.backgrounds_dir()}  (now {len(backgrounds())})")
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles may not be UTF-8
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    setup_logging(paths.log_dir())
    if args.command == "fix":
        return cmd_fix(args)
    if args.command in ("quote", "brand"):
        settings = paths.Settings.load()
        return cmd_quote(settings, args) if args.command == "quote" else cmd_brand(settings, args)
    store = open_db(paths.db_path())
    try:
        if args.command == "pages":
            return cmd_pages(store)
        if args.command == "log":
            return cmd_log(store, args)
        if args.command in ("queue", "add", "slot", "schedule", "dry-run"):
            command = {"queue": cli_plan.cmd_queue, "add": cli_plan.cmd_add, "slot": cli_plan.cmd_slot,
                       "schedule": cli_plan.cmd_schedule, "dry-run": cli_plan.cmd_dry_run}[args.command]
            return command(store, args)
        vault, settings = Vault(), paths.Settings.load()
        if args.command == "connect":
            return cmd_connect(store, vault, settings)
        if args.command == "post-now":
            return cmd_post_now(store, vault, settings, args)
        if args.command == "run":
            return cli_plan.cmd_run(store, vault, args)
        return cmd_check(store, vault, settings)
    except (ConnectError, VaultUnavailableError, UsageError) as e:
        print(f"\n{e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130
    finally:
        store.close()
