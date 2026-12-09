"""Building blocks shared by the screens."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QInputDialog, QLabel, QListWidget, QMessageBox, QVBoxLayout, QWidget

from itposts.app.context import AppContext


class Screen(QWidget):
    """A screen with a heading and a short line under it. Real screens add their content."""

    title = ""
    subtitle = ""

    def __init__(self, store, ctx: AppContext | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store
        self.ctx = ctx or AppContext()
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

    # dialogs (tests replace these) -------------------------------------------------
    def ask(self, title: str, text: str) -> bool:
        answer = QMessageBox.question(self, title, text,
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                      QMessageBox.StandardButton.No)
        return answer == QMessageBox.StandardButton.Yes

    def tell(self, title: str, text: str) -> None:
        box = QMessageBox(QMessageBox.Icon.Information, title, text, QMessageBox.StandardButton.Ok, self)
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.exec()

    def ask_text(self, title: str, label: str, value: str = "") -> str | None:
        text, ok = QInputDialog.getText(self, title, label, text=value)
        return text if ok else None


class Placeholder(Screen):
    coming = ""

    def __init__(self, store, ctx: AppContext | None = None, parent: QWidget | None = None):
        super().__init__(store, ctx, parent)
        note = QLabel(self.coming)
        note.setObjectName("placeholder")
        note.setWordWrap(True)
        note.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.layout_.addWidget(note)
        self.layout_.addStretch(1)


def label(text: str, name: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName(name)
    lab.setWordWrap(True)
    return lab


def plain_list(rows: int) -> QListWidget:
    lst = QListWidget()
    lst.setProperty("role", "list")
    lst.setSelectionMode(QListWidget.SelectionMode.NoSelection)
    lst.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    lst.setWordWrap(True)
    lst.setProperty("max_rows", rows)
    return lst


def fit_rows(lst: QListWidget) -> None:
    """As tall as its rows (up to max_rows of them), so a short list leaves no empty box."""
    rows = min(lst.count(), lst.property("max_rows"))
    height = sum(lst.sizeHintForRow(i) for i in range(rows)) + 2 * lst.frameWidth() + 8
    lst.setFixedHeight(max(height, 30))
