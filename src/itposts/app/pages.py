"""Pages screen: the connected Facebook Pages, whether each still works, and what to do if not.

The health check (several Facebook calls per Page) runs in the background; results are kept in
the database, so the last result shows straight away. It runs by itself when the screen is first
opened (if the last check is over an hour old) and with "Check again".
"""

from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from itposts.app.background import run_in_background
from itposts.app.base import Screen, label
from itposts.app.context import AppContext
from itposts.app.health import OK, PROBLEM, WARNING, HealthRecord, check_and_save, load_health
from itposts.db import Page
from itposts.facebook.graph import GraphError
from itposts.log import get_logger, redact

log = get_logger()

RECHECK_AFTER = timedelta(hours=1)

STATUS = {
    OK: ("✔  Working", "ok"),
    WARNING: ("✔  Working, with a note", "warning"),
    PROBLEM: ("✖  Not working: posts to this Page will fail", "problem"),
    None: ("Not checked yet", "unknown"),
}

class PageCard(QFrame):
    """One Page: name, health, and its buttons."""

    def __init__(self, screen: PagesScreen, page: Page, health: HealthRecord | None):
        super().__init__()
        self.page = page
        self.setObjectName("pageCard")
        state = health.state if health else None
        text, css = STATUS[state]
        self.setProperty("health", css)

        box = QVBoxLayout(self)
        box.setContentsMargins(16, 12, 16, 12)
        box.setSpacing(4)
        top = QHBoxLayout()
        top.addWidget(label(page.name, "pageName"), 1)
        self.enabled_box = QCheckBox("Post to this Page")
        self.enabled_box.setChecked(page.enabled)
        self.enabled_box.toggled.connect(lambda on: screen.set_enabled(page, on))
        top.addWidget(self.enabled_box)
        box.addLayout(top)

        self.status = label(text, "pageStatus")
        self.status.setProperty("health", css)
        box.addWidget(self.status)
        notes = (health.problems + health.warnings) if health else []
        self.notes = label("\n".join(f"• {n}" for n in notes), "pageNotes")
        self.notes.setVisible(bool(notes))
        box.addWidget(self.notes)
        if not page.enabled:
            box.addWidget(label("Switched off: scheduled posts skip this Page.", "hint"))

        bottom = QHBoxLayout()
        bottom.addWidget(label(f"Facebook Page ID {page.fb_page_id}", "hint"), 1)
        self.reconnect_button = QPushButton("Reconnect")
        self.reconnect_button.clicked.connect(screen.reconnect)
        self.remove_button = QPushButton("Remove")
        self.remove_button.clicked.connect(lambda: screen.remove(page))
        bottom.addWidget(self.reconnect_button)
        bottom.addWidget(self.remove_button)
        box.addLayout(bottom)


class PagesScreen(Screen):
    title = "Pages"
    subtitle = "Your connected Facebook Pages, and whether the app can still post to them."

    wizard_requested = Signal()     # Add Pages / Reconnect: the window opens the setup wizard

    def __init__(self, store, ctx: AppContext | None = None, parent: QWidget | None = None):
        super().__init__(store, ctx, parent)
        self.clock = datetime.now
        self.checking = False
        self._auto_checked = False
        self.cards: dict[int, PageCard] = {}
        self._last_checked: datetime | None = None

        bar = QHBoxLayout()
        self.checked_label = label("", "hint")
        bar.addWidget(self.checked_label, 1)
        self.add_button = QPushButton("Add Pages")
        self.add_button.clicked.connect(self.reconnect)
        self.check_button = QPushButton("Check again")
        self.check_button.clicked.connect(self.check_now)
        bar.addWidget(self.add_button)
        bar.addWidget(self.check_button)
        self.layout_.addLayout(bar)

        self.empty = label("No Pages connected yet. Click “Add Pages” to connect one.", "placeholder")
        self.layout_.addWidget(self.empty)
        self.list_widget = QWidget()
        self.list_box = QVBoxLayout(self.list_widget)
        self.list_box.setContentsMargins(0, 0, 0, 0)
        self.list_box.setSpacing(10)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(self.list_widget)
        self.layout_.addWidget(scroll, 1)
        self.refresh()

    # showing --------------------------------------------------------------------
    def refresh(self) -> None:
        while self.list_box.count():
            w = self.list_box.takeAt(0).widget()
            if w is not None:
                w.hide()               # off screen now; Qt frees it a moment later
                w.deleteLater()
        self.cards.clear()
        pages = self.store.list_pages()
        last = None
        for page in pages:
            health = load_health(self.store, page.id)
            if health and (last is None or health.checked_at > last):
                last = health.checked_at
            card = PageCard(self, page, health)
            self.cards[page.id] = card
            self.list_box.addWidget(card)
        self.list_box.addStretch(1)
        self.empty.setVisible(not pages)
        self.check_button.setEnabled(bool(pages) and not self.checking)
        if self.checking:
            self.checked_label.setText("Checking with Facebook…")
        elif last:
            self.checked_label.setText(f"Last checked {last:%a %d %b at %H:%M}.")
        else:
            self.checked_label.setText("")
        self._last_checked = last

    def showEvent(self, event) -> None:  # noqa: N802 - Qt's name
        super().showEvent(event)
        if not self._auto_checked and self.cards:
            self._auto_checked = True
            last = self._last_checked
            if last is None or self.clock() - last > RECHECK_AFTER:
                self.check_now()

    # actions --------------------------------------------------------------------
    def check_now(self) -> None:
        if self.checking:
            return
        self.checking = True
        self.check_button.setEnabled(False)
        self.checked_label.setText("Checking with Facebook…")
        run_in_background(lambda: check_and_save(self.ctx, self.clock()), self._checked, self._check_failed)

    def _checked(self, _count) -> None:
        self.checking = False
        self.refresh()

    def _check_failed(self, error: BaseException) -> None:
        self.checking = False
        self.refresh()
        msg = error.friendly() if isinstance(error, GraphError) else str(error)
        self.checked_label.setText(f"The check didn't finish: {redact(msg)}")

    def set_enabled(self, page: Page, on: bool) -> None:
        self.store.set_page_enabled(page.id, on)
        log.info("page %s switched %s", page.name, "on" if on else "off")
        self.refresh()

    def remove(self, page: Page) -> None:
        slots, fixed = self.store.page_only_uses(page.id)
        extra = []
        if slots:
            extra.append(f"{len(slots)} weekly posting time(s) post only to this Page; they will be "
                         "switched off.")
        if fixed:
            extra.append(f"{len(fixed)} one-off post(s) planned only for this Page will be cancelled.")
        text = (f"Remove “{page.name}” from the app?\n\nNothing changes on Facebook, and the "
                "list of what was posted is kept. You can add the Page again later."
                + "".join(f"\n\n{e}" for e in extra))
        if not self.ask("Remove Page", text):
            return
        self.store.remove_page(page.id)
        try:
            self.ctx.vault.delete_page_token(page.fb_page_id)
        except Exception:  # noqa: BLE001 - the Page is gone either way; a stray token is harmless
            log.exception("couldn't delete the saved connection of %s", page.name)
        log.info("page %s removed", page.name)
        self.refresh()

    def reconnect(self) -> None:
        self.wizard_requested.emit()

    def connected(self) -> None:
        """The wizard connected Pages: show them and check them again."""
        self._auto_checked = True
        self.refresh()
        if self.cards and not self.checking:
            self.check_now()

    # dialogs (replaced in tests) ---------------------------------------------------
    def ask(self, title: str, text: str) -> bool:
        answer = QMessageBox.question(self, title, text,
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                      QMessageBox.StandardButton.No)
        return answer == QMessageBox.StandardButton.Yes

    def tell(self, title: str, text: str) -> None:
        box = QMessageBox(QMessageBox.Icon.Information, title, text, QMessageBox.StandardButton.Ok, self)
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.exec()
