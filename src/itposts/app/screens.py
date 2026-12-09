"""The screens behind the sidebar. Until their tasks are built they say what's coming."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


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


class HomeScreen(Placeholder):
    title = "Home"
    subtitle = "Posting status and what's coming up."
    coming = "Coming next (task 2): whether posting is on, the next posts, and anything that needs you."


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
