"""The screens behind the sidebar. Until their tasks are built they say what's coming."""

from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from itposts.events import ATTENTION, TITLES, EventKind
from itposts.planner import plan_ahead


class Screen(QWidget):
    """A screen with a heading and a short line under it. Real screens add their content."""

    title = ""
    subtitle = ""

    def __init__(self, store, parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(28, 22, 28, 22)
        self.layout_.setSpacing(10)
        heading = QLabel(self.title)
        heading.setObjectName("heading")
        self.layout_.addWidget(heading)
        if self.subtitle:
            sub = QLabel(self.subtitle)
            sub.setObjectName("subtitle")
            sub.setWordWrap(True)
            self.layout_.addWidget(sub)

    def refresh(self) -> None:
        """Called when the screen is shown; reload what it displays."""


class Placeholder(Screen):
    coming = ""

    def __init__(self, store, parent: QWidget | None = None):
        super().__init__(store, parent)
        note = QLabel(self.coming)
        note.setObjectName("placeholder")
        note.setWordWrap(True)
        note.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.layout_.addWidget(note)
        self.layout_.addStretch(1)


STATUS_TITLES = {
    "starting": "Starting…",
    "on": "Posting is on",
    "paused": "Posting is paused",
    "blocked": "Posting is waiting",
    "error": "Posting hit a problem",
}


def _label(text: str, name: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName(name)
    lab.setWordWrap(True)
    return lab


def _plain_list(rows: int) -> QListWidget:
    lst = QListWidget()
    lst.setProperty("role", "list")
    lst.setSelectionMode(QListWidget.SelectionMode.NoSelection)
    lst.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    lst.setWordWrap(True)
    lst.setProperty("max_rows", rows)
    return lst


def _fit(lst: QListWidget) -> None:
    """As tall as its rows (up to max_rows of them), so a short list leaves no empty box."""
    rows = min(lst.count(), lst.property("max_rows"))
    height = sum(lst.sizeHintForRow(i) for i in range(rows)) + 2 * lst.frameWidth() + 8
    lst.setFixedHeight(max(height, 30))


class HomeScreen(Screen):
    title = "Home"
    subtitle = "Posting status and what's coming up."
    COMING = 5
    LOOK_AHEAD = timedelta(days=14)

    pause_requested = Signal(bool)     # True = pause, False = resume

    def __init__(self, store, parent: QWidget | None = None):
        super().__init__(store, parent)
        self.clock = datetime.now
        self.state = "starting"

        self.card = QFrame()
        self.card.setObjectName("statusCard")
        row = QHBoxLayout(self.card)
        row.setContentsMargins(16, 12, 16, 12)
        texts = QVBoxLayout()
        self.status_title = _label(STATUS_TITLES["starting"], "statusTitle")
        self.status_text = _label("", "subtitle")
        texts.addWidget(self.status_title)
        texts.addWidget(self.status_text)
        row.addLayout(texts, 1)
        self.pause_button = QPushButton("Pause posting")
        self.pause_button.setMinimumWidth(140)
        self.pause_button.clicked.connect(self._pause_clicked)
        row.addWidget(self.pause_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.layout_.addWidget(self.card)

        self.layout_.addWidget(_label("Coming up", "section"))
        self.coming = _plain_list(self.COMING)
        self.coming_empty = _label("Nothing planned yet. Weekly posting times come with the Schedule "
                                   "screen (for now: itposts slot add).", "hint")
        self.layout_.addWidget(self.coming)
        self.layout_.addWidget(self.coming_empty)

        head = QHBoxLayout()
        head.addWidget(_label("Needs you", "section"), 1)
        self.seen_button = QPushButton("Mark as seen")
        self.seen_button.clicked.connect(self.mark_seen)
        head.addWidget(self.seen_button, 0, Qt.AlignmentFlag.AlignBottom)
        self.layout_.addLayout(head)
        self.alerts = _plain_list(5)
        self.alerts_empty = _label("Nothing needs you right now.", "hint")
        self.layout_.addWidget(self.alerts)
        self.layout_.addWidget(self.alerts_empty)
        self.layout_.addStretch(1)
        self.set_status("starting", "Starting…")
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
        _fit(self.coming)
        self.coming.setVisible(self.coming.count() > 0)
        self.coming_empty.setVisible(self.coming.count() == 0)

        self.alerts.clear()
        for row in self.store.list_events(5, kinds=ATTENTION, unseen_only=True):
            at = datetime.fromisoformat(row["at"])
            title = TITLES.get(EventKind(row["kind"]), row["kind"])
            self.alerts.addItem(QListWidgetItem(f"{at:%a %d %b %H:%M}    {title}: {row['message']}"))
        _fit(self.alerts)
        has = self.alerts.count() > 0
        self.alerts.setVisible(has)
        self.alerts_empty.setVisible(not has)
        self.seen_button.setVisible(has)

    def mark_seen(self) -> None:
        self.store.mark_events_seen()
        self.refresh()


class LibraryScreen(Placeholder):
    title = "Library"
    subtitle = "Your photos, videos, texts and quotes, organised in queues."
    coming = "Coming in task 5: queues, thumbnails, drag-and-drop, titles and descriptions."


class ScheduleScreen(Placeholder):
    title = "Schedule"
    subtitle = "Weekly posting times and one-off posts."
    coming = "Coming in task 7: weekday and time drop-downs, post type, queue and Pages."


class UpcomingScreen(Placeholder):
    title = "Upcoming"
    subtitle = "The next two weeks, and what was posted recently."
    coming = "Coming in task 8: skip, post now and edit for each upcoming post."


class ActivityScreen(Placeholder):
    title = "Activity"
    subtitle = "Everything that happened: posts, problems and reminders."
    coming = "Coming in task 9."


class PagesScreen(Placeholder):
    title = "Pages"
    subtitle = "Your connected Facebook Pages and their health."
    coming = "Coming in tasks 3 and 4: health checks, reconnecting, and a setup wizard."


class SettingsScreen(Placeholder):
    title = "Settings"
    subtitle = "Branding for quote cards, starting with Windows, notifications."
    coming = "Coming in task 9."


SCREENS: list[tuple[str, type[Screen]]] = [
    ("Home", HomeScreen),
    ("Library", LibraryScreen),
    ("Schedule", ScheduleScreen),
    ("Upcoming", UpcomingScreen),
    ("Activity", ActivityScreen),
    ("Pages", PagesScreen),
    ("Settings", SettingsScreen),
]
