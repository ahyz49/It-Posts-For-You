"""Asking for a secret in a console window, reliably on Windows.

In the classic Windows console, a hidden prompt (getpass) receives Ctrl+V as the control
character "\\x16" instead of pasting. So the default way here is: the user copies the secret,
presses Enter on an empty prompt, and we read it from the clipboard. Typing or right-click
pasting still works. Whatever arrives is cleaned of control characters and checked for the
expected shape before it is used; the secret itself is never printed.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Callable
from getpass import getpass

APP_SECRET_RE = re.compile(r"^[0-9a-fA-F]{32}$")
TOKEN_RE = re.compile(r"^EAA[A-Za-z0-9]{40,}$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f\s]")


def clean(value: str) -> str:
    """Drop whitespace and control characters (such as the ^V a failed paste leaves)."""
    return _CONTROL.sub("", value or "")


def read_clipboard() -> str:
    """The clipboard's text, or '' if it can't be read. Windows only for now."""
    if sys.platform != "win32":
        return ""
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", "Get-Clipboard -Raw"],
            capture_output=True, text=True, timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout if out.returncode == 0 else ""


def is_app_secret(v: str) -> bool:
    return bool(APP_SECRET_RE.match(v))


def is_user_token(v: str) -> bool:
    return bool(TOKEN_RE.match(v))


def ask_secret(
    label: str,
    looks_right: Callable[[str], bool],
    hint: str,
    *,
    attempts: int = 3,
    prompt: Callable[[str], str] = getpass,
    clipboard: Callable[[], str] | None = None,
    say: Callable[[str], None] = print,
) -> str:
    clipboard = clipboard or read_clipboard
    for _ in range(attempts):
        raw = prompt(f"{label}: copy it, then press Enter here (hidden): ")
        value = clean(raw)
        source = "what you typed"
        if not value:
            value, source = clean(clipboard()), "the clipboard"
            if not value:
                say("  Nothing found. Copy it first (select it, then Ctrl+C), then press Enter here.")
                continue
        if looks_right(value):
            say(f"  {label} received ({len(value)} characters).")
            return value
        say(f"  That doesn't look like the {label} ({source} has {len(value)} characters). {hint}")
    raise ValueError(f"No valid {label} after {attempts} tries.")
