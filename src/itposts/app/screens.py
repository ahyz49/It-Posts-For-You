"""The screens behind the sidebar, in sidebar order. Home lives here; the others have their own
modules."""

from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from itposts import __version__, updates
from itposts.app.activity import ActivityScreen
from itposts.app.base import Screen, fit_rows, label, plain_list
from itposts.app.context import AppContext
from itposts.app.keys import bind
from itposts.app.library_screen import LibraryScreen
from itposts.app.pages import PagesScreen
from itposts.app.schedule import ScheduleScreen
from itposts.app.settings_screen import SettingsScreen
from itposts.app.upcoming import UpcomingScreen
from itposts.events import ATTENTION, TITLES, EventKind
from itposts.planner import plan_ahead

STATUS_TITLES = {
    "starting": "Starting…",
    "on": "Posting is on",
    "paused": "Posting is paused",
    "blocked": "Posting is waiting",
    "error": "Posting hit a problem",
}


class HomeScreen(Screen):
    title = "Home"
    subtitle = "Posting status and what's coming up."
    COMING = 5
    LOOK_AHEAD = timedelta(days=14)

    pause_requested = Signal(bool)     # True = pause, False = resume
    seen_changed = Signal()            # "Mark as seen": the sidebar count changes

    def __init__(self, store, ctx: AppContext | None = None, parent: QWidget | None = None):
        super().__init__(store, ctx, parent)
        self.clock = datetime.now
        self.state = "starting"

        self.card = QFrame()
        self.card.setObjectName("statusCard")
        row = QHBoxLayout(self.card)
        row.setContentsMargins(16, 12, 16, 12)
        texts = QVBoxLayout()
        self.status_title = label(STATUS_TITLES["starting"], "statusTitle")
        self.status_text = label("", "subtitle")
        texts.addWidget(self.status_title)
        texts.addWidget(self.status_text)
        row.addLayout(texts, 1)
        self.pause_button = QPushButton("Pause posting")
        self.pause_button.setMinimumWidth(140)
        self.pause_button.clicked.connect(self._pause_clicked)
        row.addWidget(self.pause_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.layout_.addWidget(self.card)

        self.update_card = QFrame()                 # "Version X is available", when it is
        self.update_card.setObjectName("updateCard")
        urow = QHBoxLayout(self.update_card)
        urow.setContentsMargins(16, 10, 16, 10)
        self.update_text = label("", "postText")
        urow.addWidget(self.update_text, 1)
        self.download_button = QPushButton("Download")
        self.download_button.clicked.connect(self._download)
        urow.addWidget(self.download_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.layout_.addWidget(self.update_card)
        self.update_card.setVisible(False)

        self.layout_.addWidget(label("Coming up", "section"))
        self.coming = plain_list(self.COMING)
        self.coming_empty = label("Nothing planned yet. Add weekly posting times on the Schedule "
                                   "screen.", "hint")
        self.layout_.addWidget(self.coming)
        self.layout_.addWidget(self.coming_empty)

        head = QHBoxLayout()
        head.addWidget(label("Needs you", "section"), 1)
        self.seen_button = QPushButton("Mark as seen")
        self.seen_button.clicked.connect(self.mark_seen)
        head.addWidget(self.seen_button, 0, Qt.AlignmentFlag.AlignBottom)
        self.layout_.addLayout(head)
        self.alerts = plain_list(5)
        self.alerts_empty = label("Nothing needs you right now.", "hint")
        self.layout_.addWidget(self.alerts)
        self.layout_.addWidget(self.alerts_empty)
        self.layout_.addStretch(1)
        self.set_status("starting", "Starting…")
        bind(self, "Ctrl+P", self.pause_button)
        self.refresh()

    # status -------------------------------------------------------------------
    def set_status(self, state: str, message: str) -> None:
        self.state = state
        self.status_title.setText(STATUS_TITLES.get(state, state))
        self.status_text.setText(message)
        self.pause_button.setText("Resume posting" if state == "paused" else "Pause posting")
        self.pause_button.setEnabled(state != "starting")
        self.card.setProperty("state", state)
        self.card.style().unpolish(self.card)
        self.card.style().polish(self.card)

    def _pause_clicked(self) -> None:
        self.pause_requested.emit(self.state != "paused")

    # lists --------------------------------------------------------------------
    def refresh(self) -> None:
        now = self.clock().replace(second=0, microsecond=0)
        self.coming.clear()
        for p in plan_ahead(self.store, now, now + self.LOOK_AHEAD)[: self.COMING]:
            pages = ", ".join(p.pages) or "no Page"
            text = f"{p.at:%a %d %b  %H:%M}    {p.post_type} to {pages}    {p.content}"
            item = QListWidgetItem(text + "".join(f"\n      ⚠ {n}" for n in p.notes))
            if p.notes:
                item.setForeground(Qt.GlobalColor.darkRed)
            self.coming.addItem(item)
        fit_rows(self.coming)
        self.coming_empty.setText(self.next_step())
        self.coming.setVisible(self.coming.count() > 0)
        self.coming_empty.setVisible(self.coming.count() == 0)

        self.alerts.clear()
        for row in self.store.list_events(5, kinds=ATTENTION, unseen_only=True):
            at = datetime.fromisoformat(row["at"])
            title = TITLES.get(EventKind(row["kind"]), row["kind"])
            self.alerts.addItem(QListWidgetItem(f"{at:%a %d %b %H:%M}    {title}: {row['message']}"))
        fit_rows(self.alerts)
        has = self.alerts.count() > 0
        self.alerts.setVisible(has)
        self.alerts_empty.setVisible(not has)
        self.seen_button.setVisible(has)
        self.show_update()

    def show_update(self) -> None:
        release = updates.known(self.store)
        self.update_card.setVisible(release is not None)
        if release is not None:
            self.update_text.setText(
                f"<b>Version {release.version} is available</b> (you have {__version__}). Download it "
                "and run it: it updates the app and keeps your content, schedule and settings.")

    def _download(self) -> None:
        release = updates.known(self.store)
        if release is not None:
            self.open_url(release.url)

    def open_url(self, url: str) -> None:      # tests replace this
        QDesktopServices.openUrl(QUrl(url))

    def next_step(self) -> str:
        """With nothing coming up: the next thing to set up, one step at a time."""
        if not self.store.list_pages():
            return "Nothing planned yet. First connect your Facebook Page: Pages → Add Pages."
        if not self.store.list_queues():
            return ("Nothing planned yet. Next, make a queue in the Library and add photos, videos, "
                    "texts or quotes to it.")
        return ("Nothing planned yet. Add weekly posting times (or a one-off post) on the Schedule "
                "screen.")

    def mark_seen(self) -> None:
        self.store.mark_events_seen()
        self.refresh()
        self.seen_changed.emit()


SCREENS: list[tuple[str, type[Screen]]] = [
    ("Home", HomeScreen),
    ("Library", LibraryScreen),
    ("Schedule", ScheduleScreen),
    ("Upcoming", UpcomingScreen),
    ("Activity", ActivityScreen),
    ("Pages", PagesScreen),
    ("Settings", SettingsScreen),
]
