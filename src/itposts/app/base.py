"""Building blocks shared by the screens."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QRect, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QInputDialog,
    QLabel,
    QListWidget,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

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


class _EmptyHint(QObject):
    """Paints a grey hint inside an empty list or table (for example "No queues yet: …")."""

    def __init__(self, view: QAbstractItemView):
        super().__init__(view)
        self.view = view
        self.text = ""
        view.viewport().installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt's name
        if event.type() == QEvent.Type.Paint and self.text and self.view.model().rowCount() == 0:
            painter = QPainter(obj)
            painter.setPen(QColor("#8a94a3"))
            area = QRect(obj.rect()).adjusted(18, 18, -18, -18)
            painter.drawText(area, int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop
                                       | Qt.TextFlag.TextWordWrap), self.text)
            painter.end()
        return False


def set_empty_hint(view: QAbstractItemView, text: str) -> None:
    """What an empty list or table says (and what to do about it). Kept until changed."""
    hint = view.findChild(_EmptyHint)
    if hint is None:
        hint = _EmptyHint(view)
    hint.text = text
    view.viewport().update()


def empty_hint(view: QAbstractItemView) -> str:
    """The hint shown while ``view`` has no rows ("" when there are rows or no hint)."""
    hint = view.findChild(_EmptyHint)
    return hint.text if hint is not None and view.model().rowCount() == 0 else ""


def tab_order(*widgets: QWidget) -> None:
    """Tab moves through ``widgets`` in this order (lists before the buttons that act on them)."""
    for a, b in zip(widgets, widgets[1:], strict=False):
        QWidget.setTabOrder(a, b)
