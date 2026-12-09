#!/usr/bin/env python3
"""One-time setup: turn a short-lived user token into a never-expiring Page token.

Run this in PowerShell or Command Prompt, from the fb-poster folder:  py get_token.py
Pasting into the hidden prompts: Ctrl+V (Windows Terminal) or right-click (older
console windows). Nothing appears on screen while you paste; just press Enter.
It asks for your App ID, App Secret and a short-lived User token (from Graph API
Explorer), exchanges them, lists your Pages, and writes config.json.
Nothing is sent anywhere except graph.facebook.com.
"""
import json
import sys
import urllib.parse
import urllib.request
from getpass import getpass
from pathlib import Path

GRAPH = "https://graph.facebook.com/v21.0"
CONFIG = Path(__file__).resolve().parent / "config.json"


def get(path: str, **params) -> dict:
    url = f"{GRAPH}/{path}?{urllib.parse.urlencode(params)}"
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Graph API error {e.code}: {e.read().decode(errors='replace')}")


def main() -> None:
    app_id = input("App ID: ").strip()
    app_secret = getpass("App Secret (hidden): ").strip()
    short_token = getpass("Short-lived User token from Graph API Explorer (hidden): ").strip()

    print("Exchanging for a long-lived user token...")
    long_user = get(
        "oauth/access_token",
        grant_type="fb_exchange_token",
        client_id=app_id,
        client_secret=app_secret,
        fb_exchange_token=short_token,
    )["access_token"]

    print("Fetching your Pages...")
    pages = get("me/accounts", access_token=long_user, fields="id,name,access_token").get("data", [])
    if not pages:
        raise SystemExit("No Pages found. Make sure the token has pages_show_list and pages_manage_posts.")

    for i, p in enumerate(pages, 1):
        print(f"  {i}. {p['name']}  (id {p['id']})")
    choice = int(input("Which Page number? ").strip()) - 1
    page = pages[choice]

    # Page tokens derived from a long-lived user token do not expire.
    info = get("debug_token", input_token=page["access_token"], access_token=f"{app_id}|{app_secret}")
    expires = info.get("data", {}).get("expires_at", 0)

    CONFIG.write_text(json.dumps({
        "page_id": page["id"],
        "page_name": page["name"],
        "page_access_token": page["access_token"],
    }, indent=2), encoding="utf-8")
    # On Windows, files under C:\Users\<you> are already private to your account,
    # so no chmod is needed. Do not put this folder in OneDrive or a shared drive.
    if sys.platform != "win32":
        CONFIG.chmod(0o600)
    print(f"\nSaved config.json for '{page['name']}'.")
    print("Token expiry:", "never" if expires == 0 else f"unix {expires} (expected 0 = never)")
    print("Now test with:  py post.py --dry-run")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    main()
