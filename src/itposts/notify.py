"""Windows notifications (the pop-ups in the corner of the screen).

``windows_notifier(event)`` shows one through Windows' own notification system, by running a few
lines of Windows PowerShell in the background, so nothing extra has to be installed. The title
and message are passed as environment variables, never pasted into the script, so no text can
change what the script does. Outside Windows, or if anything goes wrong, it does nothing: a
notification is never worth stopping the app for. Phase 2's tray icon replaces this.
"""

from __future__ import annotations

import base64
import os
import subprocess
import sys
from xml.sax.saxutils import escape

from itposts.events import Event
from itposts.log import get_logger

log = get_logger()

# Windows PowerShell's own app id: always registered, so Windows shows the notification.
APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"

SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml("<toast><visual><binding template='ToastGeneric'><text>$env:ITPOSTS_TOAST_TITLE</text><text>$env:ITPOSTS_TOAST_BODY</text></binding></visual></toast>")
$toast = New-Object Windows.UI.Notifications.ToastNotification $xml
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:ITPOSTS_TOAST_APP).Show($toast)
"""


ENCODED = base64.b64encode(SCRIPT.encode("utf-16-le")).decode("ascii")  # PowerShell's -EncodedCommand


def toast_env(event: Event) -> dict[str, str]:
    body = event.message if len(event.message) <= 200 else event.message[:199] + "…"
    return {
        "ITPOSTS_TOAST_TITLE": escape(f"IT Posts For You: {event.title}", {"'": "&apos;", '"': "&quot;"}),
        "ITPOSTS_TOAST_BODY": escape(body, {"'": "&apos;", '"': "&quot;"}),
        "ITPOSTS_TOAST_APP": APP_ID,
    }


def windows_notifier(event: Event) -> None:
    if sys.platform != "win32":
        return
    try:
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-EncodedCommand", ENCODED],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            env={**os.environ, **toast_env(event)}, creationflags=subprocess.CREATE_NO_WINDOW,
        )   # not waited for: the notification shows by itself
    except OSError as e:
        log.warning("couldn't show a Windows notification: %s", e)
