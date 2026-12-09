"""Command-line entry point.

Available now:
  itposts connect   connect Facebook Pages (asks for App ID, App Secret and a token)
  itposts pages     list connected Pages
  itposts check     check every Page connection
Coming in task 10: run, dry-run, post-now.
"""

from __future__ import annotations

import argparse
import sys
from getpass import getpass

from itposts import APP_NAME, __version__, paths
from itposts.db import open_db
from itposts.facebook.connect import REQUIRED_SCOPES, ConnectError, check_pages, connect
from itposts.facebook.graph import GraphClient
from itposts.log import setup_logging
from itposts.vault import Vault, VaultUnavailableError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="itposts", description=f"{APP_NAME} command line")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("connect", help="connect Facebook Pages")
    sub.add_parser("pages", help="list connected Pages")
    sub.add_parser("check", help="check every Page connection")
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
    print("Hidden prompts show nothing while you paste (Ctrl+V or right-click). Just press Enter.\n")
    app_id = input(f"App ID [{settings.fb_app_id}]: ").strip() or settings.fb_app_id
    app_secret = getpass("App Secret (hidden): ")
    token = getpass("User token (hidden): ")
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
    store = open_db(paths.db_path())
    try:
        if args.command == "pages":
            return cmd_pages(store)
        vault, settings = Vault(), paths.Settings.load()
        if args.command == "connect":
            return cmd_connect(store, vault, settings)
        return cmd_check(store, vault, settings)
    except (ConnectError, VaultUnavailableError) as e:
        print(f"\n{e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130
    finally:
        store.close()
