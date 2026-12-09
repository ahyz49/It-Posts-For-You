#!/usr/bin/env python3
"""Publish motivational quote images to a Facebook Page via the Graph API (Windows).

The first paragraph of each entry in posts.txt is drawn onto the picture; the whole
entry (quote + hashtags) becomes the photo caption.

Usage:
  py post.py            # publish the next entry (Task Scheduler calls this 12x a day)
  py post.py --dry-run  # render + show what would be posted, publish nothing
  py post.py --force    # ignore the daily cap and minimum gap

Guards: at most MAX_PER_DAY posts per calendar day, and at least MIN_GAP_MIN
minutes between posts, so a double launch or a catch-up after sleep is safe.

Task Scheduler runs this with pythonw.exe (no console window), so everything,
including crashes, is written to post.log.

Files (all in this folder):
  config.json  - page_id + page_access_token (created by get_token.py)
  posts.txt    - one post per block, blocks separated by a line containing only ---
  state.json   - remembers which post went out last and on which date
  post.log     - plain-text log of every run
"""
import json
import mimetypes
import re
import sys
import traceback
import uuid
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path

from render import FEED, STORY, render

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "config.json"
POSTS = HERE / "posts.txt"
STATE = HERE / "state.json"
LOG = HERE / "post.log"
OUT = HERE / "out"
GRAPH = "https://graph.facebook.com/v21.0"
MAX_PER_DAY = 12
MIN_GAP_MIN = 60
ALSO_STORY = True   # also publish each quote as a Page Story (9:16)


def log(msg: str) -> None:
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}"
    print(line)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def load_posts() -> list[str]:
    # utf-8-sig strips the byte-order mark Notepad may add; Windows CRLF line
    # endings are normalised by read_text.
    text = POSTS.read_text(encoding="utf-8-sig")
    # Comment lines are "# ..." (hash + space). Hashtags like #Motivation have no space.
    lines = [ln for ln in text.splitlines() if not ln.startswith("# ")]
    # separator: a line holding only --- (stray spaces allowed)
    blocks = [b.strip() for b in re.split(r"\n[ \t]*---[ \t]*(?:\n|$)", "\n".join(lines))]
    posts = [b for b in blocks if b]
    if not posts:
        raise SystemExit("posts.txt has no posts")
    return posts


def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8-sig"))
    return {"next_index": 0, "last_posted": None, "posted_today": 0, "last_time": None}


def save_state(state: dict) -> None:
    STATE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _upload_photo(page_id: str, token: str, image: Path, caption: str, published: bool) -> dict:
    boundary = f"----fbposter{uuid.uuid4().hex}"
    ctype = mimetypes.guess_type(str(image))[0] or "image/jpeg"
    parts = []
    for name, value in (("message", caption), ("access_token", token), ("published", "true" if published else "false")):
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode()
        )
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"source\"; filename=\"{image.name}\"\r\n"
        f"Content-Type: {ctype}\r\n\r\n".encode() + image.read_bytes() + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    body = b"".join(parts)
    req = urllib.request.Request(
        f"{GRAPH}/{page_id}/photos",
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "Content-Length": str(len(body))},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Graph API error {e.code}: {e.read().decode(errors='replace')}") from None


def publish_photo(page_id: str, token: str, image: Path, caption: str) -> str:
    out = _upload_photo(page_id, token, image, caption, published=True)
    return out.get("post_id") or out.get("id", "?")


def publish_story(page_id: str, token: str, image: Path) -> str:
    """Page Story = upload the photo unpublished, then attach it to /photo_stories."""
    photo_id = _upload_photo(page_id, token, image, "", published=False)["id"]
    data = urllib.parse.urlencode({"photo_id": photo_id, "access_token": token}).encode()
    req = urllib.request.Request(f"{GRAPH}/{page_id}/photo_stories", data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            out = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Graph API error {e.code}: {e.read().decode(errors='replace')}") from None
    return out.get("post_id") or str(out)


def main(argv: list[str]) -> int:
    dry_run = "--dry-run" in argv
    force = "--force" in argv
    today = date.today().isoformat()

    posts = load_posts()
    state = load_state()

    if state.get("last_posted") != today:
        state["posted_today"] = 0
    if not force and not dry_run:
        if state["posted_today"] >= MAX_PER_DAY:
            log(f"daily cap reached ({MAX_PER_DAY}) for {today}; nothing to do")
            return 0
        if state.get("last_time"):
            gap = (datetime.now() - datetime.fromisoformat(state["last_time"])).total_seconds() / 60
            if gap < MIN_GAP_MIN:
                log(f"last post was {gap:.0f} min ago (< {MIN_GAP_MIN}); skipping this run")
                return 0

    idx = state["next_index"] % len(posts)
    message = posts[idx]
    quote = message.split("\n\n")[0].strip()

    image = render(quote, OUT / f"{today}_{idx + 1:03d}.jpg", index=idx, size=FEED)
    story_img = render(quote, OUT / f"{today}_{idx + 1:03d}_story.jpg", index=idx, size=STORY) if ALSO_STORY else None

    if dry_run:
        print(f"--- would post entry {idx + 1}/{len(posts)} ---\n{message}\n--- image: {image}\n--- story: {story_img}")
        return 0

    if not CONFIG.exists():
        log("config.json missing; run  py get_token.py  first")
        return 1
    cfg = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    page_id, token = cfg.get("page_id"), cfg.get("page_access_token")
    if not page_id or not token:
        log("config.json is missing page_id or page_access_token")
        return 1

    try:
        post_id = publish_photo(page_id, token, image, message)
    except Exception as e:  # noqa: BLE001
        log(f"FAILED entry {idx + 1}: {e}")
        return 1

    log(f"posted entry {idx + 1}/{len(posts)} as {post_id} ({image.name})")
    if story_img is not None:
        try:
            story_id = publish_story(page_id, token, story_img)
            log(f"story published as {story_id} ({story_img.name})")
        except Exception as e:  # noqa: BLE001
            log(f"story FAILED for entry {idx + 1}: {e}")
    state["next_index"] = idx + 1
    state["last_posted"] = today
    state["posted_today"] = state.get("posted_today", 0) + 1
    state["last_time"] = datetime.now().isoformat(timespec="seconds")
    save_state(state)
    return 0


if __name__ == "__main__":
    # The Windows console may not be UTF-8; avoid crashes on quotes/emoji.
    # (Under pythonw.exe there is no console at all and stdout is None.)
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception:  # noqa: BLE001
        log("CRASHED:\n" + traceback.format_exc())
        sys.exit(1)
