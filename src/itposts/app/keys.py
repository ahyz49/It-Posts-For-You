"""Keyboard shortcuts: one list (shown with F1 and in Settings) and the helper that binds them.

A screen's shortcuts work only while that screen is showing. Shortcuts that press a button do
nothing while the button is greyed out, just like a click.
"""

from __future__ import annotations

from collections.abc import Callable
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QAbstractButton, QWidget

# (where, keys, what): what F1 shows, in this order
SHORTCUTS: list[tuple[str, str, str]] = [
    ("Anywhere", "Ctrl+1 … Ctrl+7", "Go to Home, Library, Schedule, Upcoming, Activity, Pages, Settings"),
    ("Anywhere", "F5", "Refresh the screen"),
    ("Anywhere", "F1", "This list of shortcuts"),
    ("Anywhere", "Ctrl+W", "Close the window (posting carries on in the tray)"),
    ("Anywhere", "Ctrl+Q", "Quit (stops posting)"),
    ("Anywhere", "Tab / Shift+Tab", "Move between the boxes and buttons"),
    ("Home", "Ctrl+P", "Pause or resume posting"),
    ("Library", "Ctrl+N", "New queue"),
    ("Library", "Ctrl+O", "Add photos or videos"),
    ("Library", "Ctrl+T", "Add text"),
    ("Library", "Ctrl+Shift+T", "Add a quote"),
    ("Library", "Enter or F2", "Edit the item (on a queue: rename it)"),
    ("Library", "Ctrl+↑ / Ctrl+↓", "Move the item up or down the queue"),
    ("Library", "Space", "Preview the item"),
    ("Library", "Delete", "Delete the item or queue"),
    ("Schedule", "Ctrl+N", "Add a weekly posting time"),
    ("Schedule", "Ctrl+Shift+N", "Add a one-off post"),
    ("Schedule", "Enter", "Edit the selected row"),
    ("Schedule", "Delete", "Delete the weekly time, or cancel the one-off post"),
    ("Upcoming", "Enter", "Edit"),
    ("Upcoming", "Space", "Preview"),
    ("Upcoming", "Delete", "Skip this one (a one-off post: cancel it)"),
    ("Upcoming", "Ctrl+Z", "Undo skip"),
    ("Activity", "Ctrl+M", "Mark all as seen"),
    ("Pages", "Ctrl+N", "Add Pages"),
]


def bind(owner: QWidget, keys: str, action: Callable[[], object] | QAbstractButton, *,
         only_when_focused: bool = False) -> QShortcut:
    """``keys`` runs ``action`` (or clicks the button) while ``owner`` is showing.

    ``only_when_focused``: only while the keyboard is in ``owner`` (e.g. Delete in a list, so it
    never deletes while you type in a box elsewhere).
    """
    shortcut = QShortcut(QKeySequence(keys), owner)
    shortcut.setContext(Qt.ShortcutContext.WidgetShortcut if only_when_focused
                        else Qt.ShortcutContext.WindowShortcut)
    if isinstance(action, QAbstractButton):
        button = action
        shortcut.activated.connect(lambda: button.isEnabled() and button.isVisible() and button.click())
        tip = button.toolTip()
        shown = QKeySequence(keys).toString(QKeySequence.SequenceFormat.NativeText)
        button.setToolTip(f"{tip}  ({shown})" if tip else shown)
    else:
        shortcut.activated.connect(action)
    return shortcut


def shortcuts_html() -> str:
    rows, last = [], None
    for where, keys, what in SHORTCUTS:
        if where != last:
            rows.append(f"<tr><td colspan='2' style='padding-top:8px'><b>{escape(where)}</b></td></tr>")
            last = where
        rows.append(f"<tr><td style='padding-right:18px'>{escape(keys)}</td><td>{escape(what)}</td></tr>")
    return "<table>" + "".join(rows) + "</table>"
