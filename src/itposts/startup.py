"""Start with Windows: a value under HKEY_CURRENT_USER\\...\\Run that starts the app in the tray
when the user signs in. Only the current user's own settings are touched (no admin rights).

Elsewhere (Linux, macOS: tests and development) there is no such entry: ``available()`` is False
and the functions do nothing.
"""

from __future__ import annotations

import sys
from pathlib import Path

from itposts import APP_NAME
from itposts.log import get_logger

log = get_logger()

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = APP_NAME
BACKGROUND = "--background"            # start in the tray, without opening the window


def available() -> bool:
    return sys.platform == "win32"


def command() -> str:
    """What Windows runs at sign-in: the installed app, or Python's windowless pythonw.exe."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" {BACKGROUND}'
    exe = Path(sys.executable)
    windowless = exe.with_name("pythonw.exe")
    if windowless.exists():
        exe = windowless
    return f'"{exe}" -m itposts.app {BACKGROUND}'


def current() -> str | None:
    """The command registered now, or None."""
    if not available():
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return value
    except FileNotFoundError:
        return None


def enabled() -> bool:
    return current() is not None


def set_enabled(on: bool) -> None:
    """Add (or refresh) or remove the entry. Raises OSError if Windows refuses."""
    if not available():
        return
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if on:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command())
        else:
            try:
                winreg.DeleteValue(key, VALUE_NAME)
            except FileNotFoundError:
                pass
    log.info("start with Windows %s", "on" if on else "off")


def sync(on: bool) -> None:
    """Make the entry match the setting (also after Python or the app moved). Never raises."""
    if not available():
        return
    try:
        if on and current() != command():
            set_enabled(True)
        elif not on and enabled():
            set_enabled(False)
    except OSError:
        log.exception("couldn't change the start-with-Windows entry")
