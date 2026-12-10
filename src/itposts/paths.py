"""Where the app keeps its files, and its (non-secret) settings.

Windows:  %LOCALAPPDATA%\\ITPostsForYou\\
Elsewhere (development only): ~/.local/share/itposts/
Override with the ITPOSTS_HOME environment variable (used by tests, and handy for a
second, separate setup on the same PC).

    ITPostsForYou\\
        itposts.db      schedule, content, history (no tokens)
        settings.json   app preferences (no tokens)
        media\\          fixed copies of photos and videos, rendered quote cards
        logs\\           itposts.log (+ rotated copies)
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

APP_DIR_NAME = "ITPostsForYou"


def app_dir() -> Path:
    if override := os.environ.get("ITPOSTS_HOME"):
        base = Path(override)
    elif sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        base = Path(local) / APP_DIR_NAME
    else:
        base = Path.home() / ".local" / "share" / "itposts"
    for sub in ("", "media", "logs", "backgrounds"):
        (base / sub).mkdir(parents=True, exist_ok=True)
    return base


def db_path() -> Path:
    return app_dir() / "itposts.db"


def run_lock_path() -> Path:
    """Held by whichever copy is posting (the app or ``itposts run``), so only one ever posts."""
    return app_dir() / "run.lock"


def media_dir() -> Path:
    return app_dir() / "media"


def log_dir() -> Path:
    return app_dir() / "logs"


def backgrounds_dir() -> Path:
    """Photos to use behind quote cards (optional; without them a background is drawn)."""
    return app_dir() / "backgrounds"


def settings_path() -> Path:
    return app_dir() / "settings.json"


@dataclass
class Settings:
    """App preferences. Nothing secret belongs here: tokens and the app secret go in the vault."""

    fb_app_id: str = ""            # the Facebook app used to connect (not secret)
    invited_by: str = ""           # set when that app is a friend's, joined with an invite code
    start_with_windows: bool = True
    notify_on_post: bool = False   # a pop-up for every successful post (problems always get one)
    dry_run: bool = False          # render and log, but publish nothing
    check_for_updates: bool = True
    # quote-card branding (see cards.Brand)
    brand_monogram: str = ""
    brand_name: str = ""
    brand_watermark: str = ""
    brand_gold_light: list[int] = field(default_factory=lambda: [245, 215, 122])
    brand_gold_dark: list[int] = field(default_factory=lambda: [184, 134, 11])

    @classmethod
    def load(cls, path: Path | None = None) -> Settings:
        path = path or settings_path()
        if not path.exists():
            return cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return cls()  # a damaged file must not stop the app; defaults are safe
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in raw.items() if k in known})

    def save(self, path: Path | None = None) -> None:
        path = path or settings_path()
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        tmp.replace(path)  # atomic, so a crash never leaves half a file
