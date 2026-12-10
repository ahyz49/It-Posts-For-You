"""Activity screen: everything the app did or noticed, newest first.

"Needs me" shows only what asks for something from the user (failed, missed, queue empty,
reconnect). Those not yet seen are bold and counted on the sidebar until "Mark all as seen".
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from itposts import paths
from itposts.app.base import Screen, label, set_empty_hint
from itposts.app.context import AppContext
from itposts.app.keys import bind
from itposts.events import ATTENTION, TITLES, EventKind

SHOWN = 300
FILTERS = {
    "Everything": None,
    "Needs me": sorted(ATTENTION),
    "Posts": [EventKind.POSTED],
    "Problems and retries": [EventKind.FAILED, EventKind.RETRYING, EventKind.RECONNECT, EventKind.LIMIT],
}
EMPTY = {
    "Everything": "Nothing has happened yet.\nPosts, problems and reminders show here as they happen.",
    "Needs me": "Nothing needs you right now.",
    "Posts": "Nothing posted yet.",
    "Problems and retries": "No problems.",
}


def unseen_count(store) -> int:
    """For the sidebar: things that need the user and haven't been seen yet."""
    return store.count_unseen(ATTENTION)


def open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


class ActivityScreen(Screen):
    title = "Activity"
    subtitle = "Everything that happened: posts, problems and reminders (kept for 90 days)."

    seen_changed = Signal()            # the sidebar count must be updated

    def __init__(self, store, ctx: AppContext | None = None, parent: QWidget | None = None):
        super().__init__(store, ctx, parent)
        head = QHBoxLayout()
        head.addWidget(label("Show:", "hint"))
        self.filter = QComboBox()
        self.filter.addItems(list(FILTERS))
        head.addWidget(self.filter)
        head.addStretch(1)
        self.seen_button = QPushButton("Mark all as seen")
        self.log_button = QPushButton("Open log folder")
        self.log_button.setToolTip("The detailed log files, for when something needs looking into")
        head.addWidget(self.seen_button)
        head.addWidget(self.log_button)
        self.layout_.addLayout(head)
        self.list = QTreeWidget()
        self.list.setHeaderLabels(["When", "What", "Details"])
        self.list.setRootIsDecorated(False)
        self.list.setWordWrap(True)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.list.header().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.list.header().setStretchLastSection(True)
        self.layout_.addWidget(self.list, 1)
        self.hint = label("", "hint")
        self.layout_.addWidget(self.hint)

        self.filter.currentTextChanged.connect(lambda _t: self.refresh())
        self.seen_button.clicked.connect(self.mark_seen)
        self.log_button.clicked.connect(lambda: self.open_folder(paths.log_dir()))
        bind(self, "Ctrl+M", self.seen_button)
        self.refresh()

    def open_folder(self, path: Path) -> None:      # tests replace this
        open_folder(path)

    def refresh(self) -> None:
        kinds = FILTERS[self.filter.currentText()]
        rows = self.store.list_events(SHOWN, kinds=kinds)
        self.list.clear()
        today = datetime.now().date()
        for r in rows:
            at = datetime.fromisoformat(r["at"])
            when = f"{at:%H:%M}" if at.date() == today else f"{at:%a %d %b, %H:%M}"
            kind = EventKind(r["kind"])
            row = QTreeWidgetItem([when, TITLES[kind], r["message"]])
            row.setToolTip(2, r["message"])
            if not r["seen"] and kind in ATTENTION:
                for c in range(3):
                    f = row.font(c)
                    f.setBold(True)
                    row.setFont(c, f)
            self.list.addTopLevelItem(row)
        unseen = unseen_count(self.store)
        self.seen_button.setEnabled(unseen > 0)
        set_empty_hint(self.list, EMPTY[self.filter.currentText()])
        self.hint.setText(f"{unseen} new thing(s) need you: shown in bold." if rows and unseen else "")

    def mark_seen(self) -> None:
        self.store.mark_events_seen()
        self.refresh()
        self.seen_changed.emit()
