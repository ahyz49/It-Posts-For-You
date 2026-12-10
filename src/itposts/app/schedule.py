"""Schedule screen: weekly posting times (slots) and one-off posts.

A weekly time posts the next suitable item from a queue on the chosen days. A one-off post
publishes one particular item once, at a date and time. Both go to the Pages ticked.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from itposts.app.background import run_in_background
from itposts.app.base import Screen, label, set_empty_hint, tab_order
from itposts.app.context import AppContext
from itposts.app.errors import plain_error
from itposts.app.keys import bind
from itposts.app.library_screen import FILE_FILTER, NAMES, counts_text, describe
from itposts.db import COMPATIBLE, WEEKDAYS, ItemKind, PostType, Slot
from itposts.library import copy_in, forget_file, kind_of
from itposts.log import get_logger
from itposts.preview import LABELS

log = get_logger()

ID = Qt.ItemDataRole.UserRole
DAY_NAMES = {"mon": "Mon", "tue": "Tue", "wed": "Wed", "thu": "Thu", "fri": "Fri", "sat": "Sat", "sun": "Sun"}
TYPE_ORDER = [PostType.PHOTO, PostType.REEL, PostType.VIDEO, PostType.STORY, PostType.TEXT]
MINUTES = [f"{m:02d}" for m in range(0, 60, 5)]
OK_CANCEL = QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
CHECKABLE = Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
NEW_KINDS = {"text": ItemKind.TEXT, "quote": ItemKind.QUOTE, "file": None}


def days_text(days: list[str]) -> str:
    days = [d for d in WEEKDAYS if d in days]
    if len(days) == 7:
        return "Every day"
    if days == list(WEEKDAYS[:5]):
        return "Weekdays (Mon–Fri)"
    if days == list(WEEKDAYS[5:]):
        return "Weekends"
    return ", ".join(DAY_NAMES[d] for d in days)


def kinds_text(post_type: PostType) -> str:
    """What a post type can publish, in words: 'photos or quotes'."""
    order = (ItemKind.IMAGE, ItemKind.VIDEO, ItemKind.TEXT, ItemKind.QUOTE)
    names = [NAMES[k] + "s" for k in order if k in COMPATIBLE[post_type]]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def empty_warning(store, queue_id: int, post_type: PostType) -> str:
    """A warning when the queue has nothing this post type can use, else ''."""
    if store.remaining(queue_id, post_type):
        return ""
    name = dict(store.list_queues()).get(queue_id, "?")
    counts = store.queue_counts(queue_id)
    has = f"It has {counts_text(counts)}." if counts else "It's empty."
    return (f"The queue “{name}” has nothing a {LABELS[post_type]} can use ({kinds_text(post_type)}). "
            f"{has} Each time will be skipped until you add some in the Library.")


def time_combos(hhmm: str | None = None) -> tuple[QComboBox, QComboBox]:
    hour, minute = QComboBox(), QComboBox()
    hour.addItems([f"{h:02d}" for h in range(24)])
    minute.addItems(MINUTES)
    if hhmm:
        h, m = hhmm.split(":")
        hour.setCurrentText(h)
        if m not in MINUTES:                      # a time made elsewhere, e.g. 17:47: keep it
            minute.addItem(m)
        minute.setCurrentText(m)
    return hour, minute


def type_combo(choices: list[PostType], current: PostType | None = None) -> QComboBox:
    box = QComboBox()
    for t in choices:
        box.addItem(LABELS[t], t)
    if current is not None and box.findData(current) >= 0:
        box.setCurrentIndex(box.findData(current))
    return box


class PageChecks(QWidget):
    """One tick box per Page. New posts start with the Pages that are switched on."""

    def __init__(self, pages, chosen: list[int] | None = None):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.boxes: dict[int, QCheckBox] = {}
        for p in pages:
            cb = QCheckBox(p.name + ("" if p.enabled else "  (switched off on the Pages screen)"))
            cb.setChecked(p.id in chosen if chosen is not None else p.enabled)
            box.addWidget(cb)
            self.boxes[p.id] = cb

    def chosen(self) -> list[int]:
        return [pid for pid, cb in self.boxes.items() if cb.isChecked()]

    def set_chosen(self, ids: list[int]) -> None:
        for pid, cb in self.boxes.items():
            cb.setChecked(pid in ids)


# ---------------------------------------------------------------- weekly times


class SlotDialog(QDialog):
    def __init__(self, parent: QWidget | None, store, slot: Slot | None = None):
        super().__init__(parent)
        self.store = store
        self.setWindowTitle("Edit posting time" if slot else "New posting time")
        self.setMinimumWidth(520)
        form = QFormLayout(self)

        self.name = QLineEdit(slot.name if slot else "")
        self.name.setPlaceholderText("Optional, for example “Morning quote”")
        form.addRow("Name", self.name)

        days = QWidget()
        grid = QGridLayout(days)
        grid.setContentsMargins(0, 0, 0, 0)
        self.every_day = QCheckBox("Every day")
        grid.addWidget(self.every_day, 0, 0, 1, 4)
        self.days: dict[str, QCheckBox] = {}
        for i, d in enumerate(WEEKDAYS):
            cb = QCheckBox(DAY_NAMES[d])
            cb.setChecked(d in slot.weekdays if slot else True)
            cb.toggled.connect(self._day_toggled)
            grid.addWidget(cb, 1, i)
            self.days[d] = cb
        self.every_day.setChecked(all(cb.isChecked() for cb in self.days.values()))
        self.every_day.clicked.connect(self._every_day_clicked)
        form.addRow("Days", days)

        row = QHBoxLayout()
        self.hour, self.minute = time_combos(slot.time if slot else "09:00")
        row.addWidget(self.hour)
        row.addWidget(QLabel(":"))
        row.addWidget(self.minute)
        row.addStretch(1)
        form.addRow("Time", row)

        self.post_type = type_combo(TYPE_ORDER, slot.post_type if slot else None)
        form.addRow("Post type", self.post_type)

        self.queue = QComboBox()
        for qid, name in store.list_queues():
            self.queue.addItem(name, qid)
        if slot and self.queue.findData(slot.queue_id) >= 0:
            self.queue.setCurrentIndex(self.queue.findData(slot.queue_id))
        form.addRow("From the queue", self.queue)

        self.pages = PageChecks(store.list_pages(), slot.page_ids if slot else None)
        form.addRow("Post to", self.pages)

        self.warning = label("", "wizardNote")
        form.addRow(self.warning)
        self.error = label("", "wizardNote")
        form.addRow(self.error)
        buttons = QDialogButtonBox(OK_CANCEL)
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.post_type.currentIndexChanged.connect(self._check)
        self.queue.currentIndexChanged.connect(self._check)
        self._check()

    def _day_toggled(self) -> None:
        self.every_day.setChecked(all(cb.isChecked() for cb in self.days.values()))

    def _every_day_clicked(self, on: bool) -> None:
        for cb in self.days.values():
            cb.blockSignals(True)
            cb.setChecked(on)
            cb.blockSignals(False)

    def _check(self) -> None:
        qid = self.queue.currentData()
        self.warning.setText(empty_warning(self.store, qid, self.post_type.currentData())
                             if qid is not None else "")

    def values(self) -> dict:
        return {"name": self.name.text().strip(),
                "weekdays": [d for d, cb in self.days.items() if cb.isChecked()],
                "time": f"{self.hour.currentText()}:{self.minute.currentText()}",
                "post_type": self.post_type.currentData(), "queue_id": self.queue.currentData(),
                "page_ids": self.pages.chosen()}

    def problem(self) -> str:
        v = self.values()
        if not v["weekdays"]:
            return "Tick at least one day."
        if v["queue_id"] is None:
            return "Make a queue in the Library first."
        if not v["page_ids"]:
            return "Tick at least one Page."
        return ""

    def _ok(self) -> None:
        self.error.setText(self.problem())
        if not self.error.text():
            self.accept()


# ---------------------------------------------------------------- one-off posts


class FixedDialog(QDialog):
    """A one-off post: when, what (from a queue or new), and where."""

    def __init__(self, parent: QWidget | None, store, fixed=None, now: datetime | None = None):
        super().__init__(parent)
        self.store, self.fixed = store, fixed
        self.file: Path | None = None
        now = now or datetime.now()
        self.setWindowTitle("Edit one-off post" if fixed else "New one-off post")
        self.setMinimumWidth(560)
        form = QFormLayout(self)

        when = datetime.fromisoformat(fixed.run_at) if fixed else (now + timedelta(hours=1)).replace(minute=0)
        row = QHBoxLayout()
        self.date = QDateEdit(QDate(when.year, when.month, when.day))
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("ddd d MMM yyyy")
        self.date.setMinimumDate(QDate(now.year, now.month, now.day))
        row.addWidget(self.date)
        self.hour, self.minute = time_combos(f"{when:%H:%M}")
        row.addWidget(self.hour)
        row.addWidget(QLabel(":"))
        row.addWidget(self.minute)
        row.addStretch(1)
        form.addRow("When", row)

        self.item = store.get_item(fixed.item_id) if fixed else None
        choices = [t for t in TYPE_ORDER if self.item is None or self.item.kind in COMPATIBLE[t]]
        self.post_type = type_combo(choices, fixed.post_type if fixed else None)
        form.addRow("Post type", self.post_type)

        # what to post
        self.source = QButtonGroup(self)
        what = QWidget()
        wbox = QVBoxLayout(what)
        wbox.setContentsMargins(0, 0, 0, 0)
        if fixed:
            wbox.addWidget(QLabel(describe(self.item) if self.item else "(deleted)"))
        else:
            self.from_queue = QRadioButton("From a queue")
            self.new_file = QRadioButton("A photo or video file")
            self.new_text = QRadioButton("New text")
            self.new_quote = QRadioButton("New quote")
            pick = QHBoxLayout()
            self.queue = QComboBox()
            for qid, name in store.list_queues():
                self.queue.addItem(name, qid)
            self.queue_item = QComboBox()
            pick.addWidget(self.queue)
            pick.addWidget(self.queue_item, 1)
            self.file_button = QPushButton("Choose file…")
            self.file_label = label("", "hint")
            frow = QHBoxLayout()
            frow.addWidget(self.file_button)
            frow.addWidget(self.file_label, 1)
            self.text = QPlainTextEdit()
            self.text.setFixedHeight(90)
            self.text.setPlaceholderText("The post text, or the quote for the card")
            for i, b in enumerate((self.from_queue, self.new_file, self.new_text, self.new_quote)):
                self.source.addButton(b, i)
            wbox.addWidget(self.from_queue)
            wbox.addLayout(pick)
            wbox.addWidget(self.new_file)
            wbox.addLayout(frow)
            trow = QHBoxLayout()
            trow.addWidget(self.new_text)
            trow.addWidget(self.new_quote)
            trow.addStretch(1)
            wbox.addLayout(trow)
            wbox.addWidget(self.text)
            self.title = QLineEdit()
            self.title.setPlaceholderText("Title (optional)")
            self.description = QLineEdit()
            self.description.setPlaceholderText("Description (optional)")
            wbox.addWidget(self.title)
            wbox.addWidget(self.description)
            (self.from_queue if self.queue.count() else self.new_file).setChecked(True)
            self.from_queue.setEnabled(self.queue.count() > 0)
            self.source.idToggled.connect(lambda *_: self._sync())
            self.queue.currentIndexChanged.connect(lambda _i: self._fill_items())
            self.file_button.clicked.connect(self._choose_file)
            self.post_type.currentIndexChanged.connect(lambda _i: self._fill_items())
        form.addRow("What", what)

        self.pages = PageChecks(store.list_pages(), fixed.page_ids if fixed else None)
        form.addRow("Post to", self.pages)
        self.error = label("", "wizardNote")
        form.addRow(self.error)
        buttons = QDialogButtonBox(OK_CANCEL)
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.now = now
        if not fixed:
            self._fill_items()
            self._sync()

    # content choice ------------------------------------------------------------
    def _sync(self) -> None:
        src = self.source.checkedId()
        self.queue.setEnabled(src == 0)
        self.queue_item.setEnabled(src == 0)
        self.file_button.setEnabled(src == 1)
        self.text.setEnabled(src in (2, 3))
        self.title.setEnabled(src != 0)
        self.description.setEnabled(src != 0)

    def _fill_items(self) -> None:
        self.queue_item.clear()
        qid = self.queue.currentData()
        if qid is None:
            return
        ok = COMPATIBLE[self.post_type.currentData()]
        reserved = {f.item_id for f in self.store.list_fixed_posts("pending")}
        for it in self.store.list_items(qid):
            if it.kind in ok and it.id not in reserved:
                self.queue_item.addItem(describe(it).split("\n")[0], it.id)
        if not self.queue_item.count():
            self.queue_item.addItem(f"(nothing here a {LABELS[self.post_type.currentData()]} can use)", None)

    def pick_file(self) -> Path | None:
        name, _ = QFileDialog.getOpenFileName(self, "Choose a photo or video", str(Path.home()), FILE_FILTER)
        return Path(name) if name else None

    def _choose_file(self) -> None:
        f = self.pick_file()
        if f:
            self.file = f
            self.file_label.setText(f.name)

    # result ---------------------------------------------------------------------
    def when(self) -> datetime:
        d: date = self.date.date().toPython()
        return datetime(d.year, d.month, d.day, int(self.hour.currentText()), int(self.minute.currentText()))

    def values(self) -> dict:
        v = {"run_at": self.when(), "post_type": self.post_type.currentData(),
             "page_ids": self.pages.chosen()}
        if self.fixed:
            return v
        src = self.source.checkedId()
        if src == 0:
            v["item_id"] = self.queue_item.currentData()
        else:
            kind = (kind_of(self.file) if self.file else None) if src == 1 else \
                (ItemKind.TEXT if src == 2 else ItemKind.QUOTE)
            v["new"] = {"kind": kind, "file": self.file if src == 1 else None,
                        "text": self.text.toPlainText().strip() if src in (2, 3) else None,
                        "title": self.title.text().strip(), "description": self.description.text().strip()}
        return v

    def problem(self) -> str:
        v = self.values()
        if v["run_at"] <= self.now:
            return "Pick a time that's still to come."
        if not v["page_ids"]:
            return "Tick at least one Page."
        ptype = v["post_type"]
        if self.fixed:
            return ""
        if "item_id" in v:
            return "" if v["item_id"] is not None else "Pick something from the queue."
        new = v["new"]
        if self.source.checkedId() == 1 and new["file"] is None:
            return "Choose a photo or video file."
        if self.source.checkedId() in (2, 3) and not new["text"]:
            return "Write the text first."
        if new["kind"] is not None and new["kind"] not in COMPATIBLE[ptype]:
            return f"A {NAMES[new['kind']]} can't be posted as a {LABELS[ptype]}; pick another post type."
        return ""

    def _ok(self) -> None:
        self.error.setText(self.problem())
        if not self.error.text():
            self.accept()


# ---------------------------------------------------------------- saving (Schedule and Upcoming)


def save_slot(screen: Screen, values: dict, slot_id: int | None) -> int | None:
    """Save the weekly-time dialog's values (asking first if its queue has nothing to post).
    Returns the slot's id, or None if not saved. ``screen`` gives the ask/tell dialogs."""
    warning = empty_warning(screen.store, values["queue_id"], values["post_type"])
    if warning and not screen.ask("Nothing to post yet", warning + "\n\nSave it anyway?"):
        return None
    args = (values["weekdays"], values["time"], values["post_type"], values["queue_id"], values["page_ids"])
    try:
        if slot_id is None:
            slot_id = screen.store.add_slot(*args, name=values["name"])
        else:
            screen.store.update_slot(slot_id, *args, name=values["name"])
    except ValueError as e:
        screen.tell("Posting time", plain_error(e))
        return None
    log.info("weekly slot %s saved: %s %s %s", slot_id, values["weekdays"], values["time"],
             values["post_type"])
    return slot_id


def edit_slot(screen: Screen, slot_id: int) -> bool:
    slot = screen.store.get_slot(slot_id)
    if slot is None:
        return False
    values = screen.slot_dialog(slot)
    return values is not None and save_slot(screen, values, slot.id) is not None


def edit_fixed_post(screen: Screen, fixed_id: int) -> bool:
    fp = screen.store.get_fixed_post(fixed_id)
    if fp is None:
        return False
    if screen.store.fixed_post_started(fp.id):
        screen.tell("One-off post", "This one is being posted right now, so it can't be changed.")
        return False
    values = screen.fixed_dialog(fp)
    if values is None:
        return False
    try:
        screen.store.update_fixed_post(fp.id, values["post_type"], values["run_at"], values["page_ids"])
    except ValueError as e:
        screen.tell("One-off post", f"Couldn't change it: {e}.")
        return False
    log.info("one-off post %s changed", fp.id)
    return True


# ---------------------------------------------------------------- the screen


def _table(headers: list[str]) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setWordWrap(True)
    t.setObjectName("scheduleTable")
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    t.horizontalHeader().setStretchLastSection(True)
    return t


def _cell(text: str, data=None) -> QTableWidgetItem:
    it = QTableWidgetItem(text)
    if data is not None:
        it.setData(ID, data)
    return it


class ScheduleScreen(Screen):
    title = "Schedule"
    subtitle = "Weekly posting times, and one-off posts on a set date."

    def __init__(self, store, ctx: AppContext | None = None, parent: QWidget | None = None):
        super().__init__(store, ctx, parent)
        self.adding = 0
        self.note = label("", "wizardNote")
        self.layout_.addWidget(self.note)

        head = QHBoxLayout()
        head.addWidget(label("Weekly posting times", "section"), 1)
        self.add_slot_button = QPushButton("Add…")
        self.edit_slot_button = QPushButton("Edit…")
        self.toggle_slot_button = QPushButton("Turn off")
        self.delete_slot_button = QPushButton("Delete")
        for b in (self.add_slot_button, self.edit_slot_button, self.toggle_slot_button,
                  self.delete_slot_button):
            head.addWidget(b)
        self.layout_.addLayout(head)
        self.slots = _table(["On", "Days", "Time", "Post type", "From the queue", "Pages", "Name", "Waiting"])
        self.layout_.addWidget(self.slots, 3)
        self.slot_hint = label("", "hint")
        self.layout_.addWidget(self.slot_hint)

        head = QHBoxLayout()
        head.addWidget(label("One-off posts", "section"), 1)
        self.add_fixed_button = QPushButton("Add…")
        self.edit_fixed_button = QPushButton("Edit…")
        self.cancel_fixed_button = QPushButton("Cancel post")
        for b in (self.add_fixed_button, self.edit_fixed_button, self.cancel_fixed_button):
            head.addWidget(b)
        self.layout_.addLayout(head)
        self.fixed = _table(["When", "Post type", "What", "Pages"])
        self.layout_.addWidget(self.fixed, 2)
        self.status = label("", "hint")
        self.layout_.addWidget(self.status)

        self.add_slot_button.clicked.connect(self.add_slot)
        self.edit_slot_button.clicked.connect(self.edit_slot)
        self.toggle_slot_button.clicked.connect(self.toggle_slot)
        self.delete_slot_button.clicked.connect(self.delete_slot)
        self.slots.cellDoubleClicked.connect(lambda *_: self.edit_slot())
        self.slots.itemChanged.connect(self._on_box_changed)
        self.slots.itemSelectionChanged.connect(self._update_buttons)
        self.add_fixed_button.clicked.connect(self.add_fixed)
        self.edit_fixed_button.clicked.connect(self.edit_fixed)
        self.cancel_fixed_button.clicked.connect(self.cancel_fixed)
        self.fixed.cellDoubleClicked.connect(lambda *_: self.edit_fixed())
        self.fixed.itemSelectionChanged.connect(self._update_buttons)
        set_empty_hint(self.slots, "No weekly posting times yet.\nClick “Add…” above to make one: for "
                                   "example a photo every weekday at 09:00.")
        set_empty_hint(self.fixed, "No one-off posts planned.\nClick “Add…” above to post something "
                                   "once, on a date and time you choose.")
        tab_order(self.slots, self.add_slot_button, self.edit_slot_button, self.toggle_slot_button,
                  self.delete_slot_button, self.fixed, self.add_fixed_button, self.edit_fixed_button,
                  self.cancel_fixed_button)
        bind(self, "Ctrl+N", self.add_slot_button)
        bind(self, "Ctrl+Shift+N", self.add_fixed_button)
        for key in ("Return", "Enter"):
            bind(self.slots, key, self.edit_slot_button, only_when_focused=True)
            bind(self.fixed, key, self.edit_fixed_button, only_when_focused=True)
        bind(self.slots, "Delete", self.delete_slot_button, only_when_focused=True)
        bind(self.fixed, "Delete", self.cancel_fixed_button, only_when_focused=True)
        self.refresh()

    # dialogs (tests replace these) -------------------------------------------------
    def slot_dialog(self, slot: Slot | None = None) -> dict | None:
        d = SlotDialog(self, self.store, slot)
        return d.values() if d.exec() == QDialog.DialogCode.Accepted else None

    def fixed_dialog(self, fixed=None) -> dict | None:
        d = FixedDialog(self, self.store, fixed)
        return d.values() if d.exec() == QDialog.DialogCode.Accepted else None

    # loading ------------------------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802 - Qt's name
        super().showEvent(event)
        self.refresh()                           # Pages and queues may have changed meanwhile

    def refresh(self) -> None:
        pages = {p.id: p for p in self.store.list_pages()}
        queues = dict(self.store.list_queues())
        if not pages:
            self.note.setText("Connect a Facebook Page first (the Pages screen), then add posting times "
                              "here.")
        elif not queues:
            self.note.setText("Make a queue in the Library first: weekly times post from a queue.")
        else:
            self.note.setText("")
        self.note.setVisible(bool(self.note.text()))
        self.add_slot_button.setEnabled(bool(pages) and bool(queues))
        self.add_fixed_button.setEnabled(bool(pages))

        keep = self._current(self.slots)
        self.slots.blockSignals(True)
        self.slots.setRowCount(0)
        for slot in self.store.list_slots():
            r = self.slots.rowCount()
            self.slots.insertRow(r)
            on = _cell("", slot.id)
            on.setFlags(CHECKABLE)
            on.setCheckState(Qt.CheckState.Checked if slot.enabled else Qt.CheckState.Unchecked)
            names = ", ".join(pages[p].name for p in slot.page_ids if p in pages)
            left = self.store.remaining(slot.queue_id, slot.post_type)
            cells = [on, _cell(days_text(slot.weekdays)), _cell(slot.time), _cell(LABELS[slot.post_type]),
                     _cell(queues.get(slot.queue_id, "?")), _cell(names), _cell(slot.name),
                     _cell(f"{left}" if left else "0 – add some!")]
            for c, cell in enumerate(cells):
                if not slot.enabled and c:
                    cell.setForeground(Qt.GlobalColor.gray)
                self.slots.setItem(r, c, cell)
            if slot.id == keep:
                self.slots.selectRow(r)
        self.slots.blockSignals(False)
        self.slot_hint.setText(
            "" if not self.slots.rowCount()
            else "Tick or untick “On” to pause a time without deleting it. “Waiting” is how many items "
                 "in its queue that post type can use.")

        keep = self._current(self.fixed)
        self.fixed.setRowCount(0)
        for fp in self.store.list_fixed_posts("pending"):
            r = self.fixed.rowCount()
            self.fixed.insertRow(r)
            item = self.store.get_item(fp.item_id)
            when = datetime.fromisoformat(fp.run_at)
            names = ", ".join(pages[p].name for p in fp.page_ids if p in pages)
            what = describe(item).split("\n")[0] if item else "(deleted)"
            for c, cell in enumerate([_cell(f"{when:%a %d %b %Y, %H:%M}", fp.id), _cell(LABELS[fp.post_type]),
                                      _cell(what), _cell(names)]):
                self.fixed.setItem(r, c, cell)
            if fp.id == keep:
                self.fixed.selectRow(r)
        self.slots.resizeRowsToContents()
        self.fixed.resizeRowsToContents()
        self._update_buttons()

    def _current(self, table: QTableWidget) -> int | None:
        rows = table.selectionModel().selectedRows() if table.selectionModel() else []
        if not rows:
            return None
        cell = table.item(rows[0].row(), 0)
        return cell.data(ID) if cell else None

    def _update_buttons(self) -> None:
        sid = self._current(self.slots)
        self.edit_slot_button.setEnabled(sid is not None)
        self.delete_slot_button.setEnabled(sid is not None)
        self.toggle_slot_button.setEnabled(sid is not None)
        slot = self.store.get_slot(sid) if sid is not None else None
        self.toggle_slot_button.setText("Turn on" if slot and not slot.enabled else "Turn off")
        fid = self._current(self.fixed)
        self.edit_fixed_button.setEnabled(fid is not None)
        self.cancel_fixed_button.setEnabled(fid is not None)

    # weekly times ---------------------------------------------------------------------
    def _save_slot(self, values: dict, slot_id: int | None) -> bool:
        slot_id = save_slot(self, values, slot_id)
        if slot_id is None:
            return False
        self.refresh()
        self._select(self.slots, slot_id)
        return True

    def add_slot(self) -> None:
        values = self.slot_dialog()
        if values is not None:
            self._save_slot(values, None)

    def edit_slot(self) -> None:
        sid = self._current(self.slots)
        if sid is not None and edit_slot(self, sid):
            self.refresh()
            self._select(self.slots, sid)

    def toggle_slot(self) -> None:
        sid = self._current(self.slots)
        slot = self.store.get_slot(sid) if sid is not None else None
        if slot is not None:
            self._set_enabled(slot.id, not slot.enabled)

    def _on_box_changed(self, cell: QTableWidgetItem) -> None:
        if cell.column() == 0 and cell.data(ID) is not None:
            self._set_enabled(cell.data(ID), cell.checkState() == Qt.CheckState.Checked)

    def _set_enabled(self, slot_id: int, on: bool) -> None:
        self.store.set_slot_enabled(slot_id, on)
        log.info("weekly slot %s turned %s", slot_id, "on" if on else "off")
        self.refresh()
        self._select(self.slots, slot_id)

    def delete_slot(self) -> None:
        sid = self._current(self.slots)
        slot = self.store.get_slot(sid) if sid is not None else None
        if slot is None:
            return
        what = f"{days_text(slot.weekdays)} at {slot.time}, {LABELS[slot.post_type]}"
        if not self.ask("Delete posting time", f"Delete this weekly posting time?\n\n{what}\n\n"
                        "What it already posted stays on Facebook. (To pause it instead, untick “On”.)"):
            return
        self.store.delete_slot(slot.id)
        log.info("weekly slot %s deleted", slot.id)
        self.refresh()

    def _select(self, table: QTableWidget, data_id: int) -> None:
        for r in range(table.rowCount()):
            if table.item(r, 0).data(ID) == data_id:
                table.selectRow(r)
                return

    # one-off posts -------------------------------------------------------------------
    def add_fixed(self) -> None:
        values = self.fixed_dialog()
        if values is None:
            return
        new = values.get("new")
        if new is None:
            self._save_fixed(values, values["item_id"])
        elif new["file"] is not None:
            self.adding += 1
            self.status.setText(f"Copying {new['file'].name} into the library…")
            run_in_background(lambda: copy_in(new["file"]), lambda dest: self._copied(values, dest),
                              self._copy_failed)
        else:
            item_id = self.store.add_item(new["kind"], text=new["text"], title=new["title"],
                                          description=new["description"])
            self._save_fixed(values, item_id)

    def _copied(self, values: dict, dest: Path) -> None:
        self.adding -= 1
        new = values["new"]
        item_id = self.store.add_item(kind_of(dest), file_path=str(dest), title=new["title"],
                                      description=new["description"])
        self.status.setText("")
        self._save_fixed(values, item_id)

    def _copy_failed(self, error: BaseException) -> None:
        self.adding -= 1
        self.status.setText(f"Couldn't add the file. {plain_error(error)}")

    def _save_fixed(self, values: dict, item_id: int) -> None:
        try:
            fid = self.store.add_fixed_post(item_id, values["post_type"], values["run_at"],
                                            values["page_ids"])
        except ValueError as e:
            self.tell("One-off post", plain_error(e))
            item = self.store.get_item(item_id)
            if item is not None and item.queue_id is None and not self.store.item_busy(item_id):
                self.store.delete_item(item_id)                 # made just for this post
                forget_file(self.store, item.file_path)
            return
        log.info("one-off post %s planned for %s", fid, values["run_at"])
        self.refresh()
        self._select(self.fixed, fid)

    def edit_fixed(self) -> None:
        fid = self._current(self.fixed)
        if fid is None:
            return
        edit_fixed_post(self, fid)
        self.refresh()
        self._select(self.fixed, fid)

    def cancel_fixed(self) -> None:
        fid = self._current(self.fixed)
        fp = self.store.get_fixed_post(fid) if fid is not None else None
        if fp is None:
            return
        item = self.store.get_item(fp.item_id)
        what = describe(item).split("\n")[0] if item else ""
        when = datetime.fromisoformat(fp.run_at)
        if not self.ask("Cancel post", f"Cancel the {LABELS[fp.post_type]} planned for "
                        f"{when:%a %d %b at %H:%M}?\n\n{what}"):
            return
        try:
            path = self.store.cancel_fixed_post(fp.id)
        except ValueError as e:
            self.tell("Cancel post", f"Couldn't cancel it: {e}.")
        else:
            forget_file(self.store, path)
            log.info("one-off post %s cancelled", fp.id)
        self.refresh()
