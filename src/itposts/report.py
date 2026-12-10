"""Problem reports: one zip a friend can send to whoever gave them the app.

``build`` writes ``IT-Posts-problem-report-<date>-<time>.zip`` into a folder (the app uses the
Desktop) with:

* ``summary.txt``: app and Windows version, the settings (settings.json holds nothing secret),
  counts of Pages, queues, items, posting times and fixed posts, the last 50 activity lines and
  the last 50 posting results, and a few quick checks (database, ffmpeg, HEIC photos);
* ``logs/``: the app's log files changed in the last 7 days, and ``crash.log``.

Everything goes through the log's redactor once more, with the vault's secrets (App Secret, Page
tokens) registered first, so a secret that somehow reached a log is still blanked. Nothing is sent
anywhere: the person sends the file themselves.
"""

from __future__ import annotations

import json
import platform
import sys
import zipfile
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from pathlib import Path

from itposts import APP_NAME, __version__, license, log, paths
from itposts.db import Store

LOG_DAYS = 7
MAX_LOG_BYTES = 5_000_000


def _windows_version() -> str:
    if sys.platform == "win32":
        try:
            v = sys.getwindowsversion()
            name = "Windows 11" if v.major == 10 and v.build >= 22000 else f"Windows {v.major}"
            return f"{name} (build {v.build}), {platform.machine()}"
        except (AttributeError, OSError):
            pass
    return platform.platform()


def _check(name: str, fn: Callable[[], str]) -> str:
    try:
        return f"ok    {name}: {fn()}"
    except Exception as e:  # noqa: BLE001 - a report must never fail because a check did
        return f"FAIL  {name}: {type(e).__name__}: {e}"


def _checks(store: Store) -> list[str]:
    def database() -> str:
        return store.conn.execute("PRAGMA integrity_check").fetchone()[0]

    def ffmpeg() -> str:
        import imageio_ffmpeg

        return Path(imageio_ffmpeg.get_ffmpeg_exe()).name

    def heic() -> str:
        import pi_heif

        return f"pi-heif {pi_heif.__version__}"

    return [_check("Database", database), _check("Video tool", ffmpeg), _check("iPhone photos", heic)]


def summary(store: Store, now: datetime) -> str:
    lines = [f"{APP_NAME} problem report, {now:%Y-%m-%d %H:%M} (this PC's time)", ""]
    lines += [
        f"App: {__version__} ({'installed app' if getattr(sys, 'frozen', False) else 'Python copy'}), "
        f"{license.current().description}",
        f"Windows: {_windows_version()}",
        f"Python: {platform.python_version()}",
        f"Time zone: {now.astimezone().tzname()} (UTC{now.astimezone():%z})",
        "",
        "## Settings",
    ]
    path = paths.settings_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    except (OSError, ValueError) as e:
        raw = {"(couldn't read settings.json)": str(e)}
    lines += [f"{k}: {v}" for k, v in raw.items()] or ["(defaults)"]

    pages = store.list_pages()
    lines += ["", f"## Pages ({len(pages)})"]
    lines += [f"- {p.name}{'' if p.enabled else ' (switched off)'}" for p in pages]
    queues = store.list_queues()
    lines += ["", f"## Queues ({len(queues)})"]
    for qid, name in queues:
        left = len(store.list_items(qid))
        used = len(store.list_items(qid, include_used=True)) - left
        lines.append(f"- {name}: {left} waiting, {used} posted")
    slots = store.list_slots()
    lines += ["", f"## Posting times: {len(slots)} ({sum(s.enabled for s in slots)} on); "
              f"fixed posts waiting: {len(store.list_fixed_posts())}"]

    lines += ["", "## Last 50 activity lines (newest first)"]
    lines += [f"{r['at']}  {r['kind']}: {r['message']}" for r in store.list_events(50)] or ["(none)"]
    lines += ["", "## Last 50 posting results (newest first)"]
    lines += [f"{r['created_at']}  {r['post_type']} {r['status']}"
              f"{'  ' + r['error'] if r['error'] else ''}" for r in store.recent_history(50)] or ["(none)"]
    lines += ["", "## Quick checks", *_checks(store)]
    return "\n".join(lines) + "\n"


def _recent_logs(log_dir: Path, now: datetime) -> list[Path]:
    if not log_dir.is_dir():
        return []
    since = (now - timedelta(days=LOG_DAYS)).timestamp()
    found = [p for p in log_dir.iterdir()
             if p.is_file() and (p.name.startswith("itposts.log") or p.name == "crash.log")
             and p.stat().st_mtime >= since]
    return sorted(found)


def _read_tail(path: Path) -> str:
    data = path.read_bytes()[-MAX_LOG_BYTES:]
    return data.decode("utf-8", errors="replace")


def build(store: Store, dest_dir: Path, *, now: datetime | None = None,
          secrets: Iterable[str] = ()) -> Path:
    now = now or datetime.now()
    for s in secrets:
        log.register_secret(s)
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / f"IT-Posts-problem-report-{now:%Y-%m-%d-%H%M}.zip"
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("summary.txt", log.redact(summary(store, now)))
        for p in _recent_logs(paths.log_dir(), now):
            try:
                z.writestr(f"logs/{p.name}", "\n".join(log.redact(ln) for ln in _read_tail(p).splitlines()))
            except OSError as e:
                z.writestr(f"logs/{p.name}.unreadable.txt", f"{type(e).__name__}: {e}")
    tmp.replace(out)
    log.get_logger().info("problem report saved: %s", out.name)
    return out


def vault_secrets(vault, store: Store) -> list[str]:
    """The secrets the vault holds, to blank out in the report (fewer if it can't be read)."""
    found: list[str] = []
    try:
        tokens = (vault.get_page_token(p.fb_page_id) for p in store.list_pages())
        for value in [vault.get_app_secret(), *tokens]:
            if value:
                found.append(value)
    except Exception:  # noqa: BLE001 - redaction by shape still applies
        pass
    return found
