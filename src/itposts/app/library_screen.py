"""Library screen: queues on the left, their content on the right.

Photos and videos are copied into the app's library (in the background, so big videos don't
freeze the window) and shown with thumbnails (also made in the background, then cached). Items
are posted from the top: reorder with Up / Down or by dragging. Files can be dragged in from
File Explorer. Already posted items are kept, greyed out, under "Already posted".
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from itposts.app.background import run_in_background
from itposts.app.base import Screen, label, set_empty_hint, tab_order
from itposts.app.context import AppContext
from itposts.app.errors import plain_error
from itposts.app.keys import bind
from itposts.app.preview_dialog import PreviewDialog
from itposts.db import COMPATIBLE, Item, ItemKind, PostType
from itposts.library import MEDIA_SUFFIXES, LibraryError, copy_in, forget_file, is_media, kind_of
from itposts.log import get_logger
from itposts.thumbs import thumbnail

log = get_logger()

ID = Qt.ItemDataRole.UserRole
FILE = Qt.ItemDataRole.UserRole + 1       # the item's file, so thumbnails need no database
ICON = QSize(88, 88)
NAMES = {ItemKind.IMAGE: "photo", ItemKind.VIDEO: "video", ItemKind.TEXT: "text", ItemKind.QUOTE: "quote"}
FILE_FILTER = "Photos and videos (" + " ".join(f"*{s}" for s in sorted(MEDIA_SUFFIXES)) + ");;All files (*)"


def counts_text(counts: dict[ItemKind, int]) -> str:
    if not counts:
        return "empty"
    parts = []
    for kind in (ItemKind.IMAGE, ItemKind.VIDEO, ItemKind.TEXT, ItemKind.QUOTE):
        n = counts.get(kind, 0)
        if n:
            parts.append(f"{n} {NAMES[kind]}{'s' if n != 1 else ''}")
    return ", ".join(parts) + " waiting"


def describe(item: Item) -> str:
    """Two lines for the list: what it is, then its title / description if any."""
    if item.kind in (ItemKind.TEXT, ItemKind.QUOTE):
        words = " ".join((item.text or "").split())
        first = f"{NAMES[item.kind].capitalize()}:  {words[:110]}{'…' if len(words) > 110 else ''}"
    else:
        first = f"{NAMES[item.kind].capitalize()}:  {Path(item.file_path or '').name}"
    extra = []
    if item.title:
        extra.append(f"Title: {item.title}")
    if item.description:
        d = " ".join(item.description.split())
        extra.append(f"Description: {d[:80]}{'…' if len(d) > 80 else ''}")
    return first + ("\n" + "   ".join(extra) if extra else "")


def _tile(kind: ItemKind) -> QIcon:
    """A plain picture for texts and quotes, and while a thumbnail is being made."""
    pm = QPixmap(ICON)
    colours = {ItemKind.QUOTE: ("#1f2a3a", "#f5d77a", "“"), ItemKind.TEXT: ("#e8edf3", "#1f2a3a", "Aa"),
               ItemKind.IMAGE: ("#dde3ea", "#8a94a3", "…"), ItemKind.VIDEO: ("#dde3ea", "#8a94a3", "▶")}
    bg, fg, mark = colours[kind]
    pm.fill(QColor(bg))
    p = QPainter(pm)
    p.setPen(QColor(fg))
    f = QFont("Georgia") if kind == ItemKind.QUOTE else QFont()
    f.setPixelSize(72 if kind == ItemKind.QUOTE else 30)
    f.setBold(True)
    p.setFont(f)
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, mark)
    p.end()
    return QIcon(pm)


def square(pm: QPixmap) -> QPixmap:
    """The thumbnail centred on a square tile, so every row's text starts at the same place."""
    side = max(pm.width(), pm.height(), 1)
    tile = QPixmap(side, side)
    tile.fill(QColor("#eef1f4"))
    p = QPainter(tile)
    p.drawPixmap((side - pm.width()) // 2, (side - pm.height()) // 2, pm)
    p.end()
    return tile


def media_in(paths: list[Path]) -> list[Path]:
    """Files as dropped or picked: folders are opened (one level), other files are kept as they
    are, so that unsupported ones can be reported."""
    out = []
    for p in paths:
        if p.is_dir():
            found = (f for f in p.iterdir() if f.is_file() and is_media(f))
            out += sorted(found, key=lambda f: f.name.lower())
        else:
            out.append(p)
    return out


class ItemList(QListWidget):
    """The waiting items: drag to reorder, or drop files from File Explorer to add them."""

    files_dropped = Signal(list)
    order_changed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("itemList")
        self.setIconSize(ICON)
        self.setSpacing(3)
        self.setWordWrap(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setAcceptDrops(True)

    @staticmethod
    def _files(event) -> list[Path]:
        md = event.mimeData()
        if not md.hasUrls():
            return []
        return [Path(u.toLocalFile()) for u in md.urls() if u.isLocalFile()]

    def dragEnterEvent(self, event) -> None:  # noqa: N802 - Qt's name
        if self._files(event):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # noqa: N802 - Qt's name
        if self._files(event):
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802 - Qt's name
        files = self._files(event)
        if files:
            event.acceptProposedAction()
            self.files_dropped.emit(files)
            return
        super().dropEvent(event)
        self.order_changed.emit()


class ItemDialog(QDialog):
    """Add or edit a text / quote, or the title and description of a photo or video."""

    def __init__(self, parent: QWidget, kind: ItemKind, item: Item | None = None):
        super().__init__(parent)
        self.kind = kind
        is_text = kind in (ItemKind.TEXT, ItemKind.QUOTE)
        action = "Edit" if item else "Add"
        self.setWindowTitle(f"{action} {NAMES[kind]}")
        self.setMinimumWidth(520)
        box = QVBoxLayout(self)
        self.text = QPlainTextEdit(item.text if item and item.text else "")
        if is_text:
            what = "The quote (drawn on a card)" if kind == ItemKind.QUOTE else "The post text"
            box.addWidget(QLabel(what))
            self.text.setMinimumHeight(120)
            box.addWidget(self.text)
        self.title = QLineEdit(item.title if item else "")
        self.description = QPlainTextEdit(item.description if item else "")
        self.description.setFixedHeight(90)
        if kind != ItemKind.TEXT:
            hint = ("Optional. In the feed they are the post text; on a Story they are drawn onto the "
                    "picture." if kind != ItemKind.QUOTE else
                    "Optional. On a Story they are drawn onto the quote card.")
            note = QLabel(hint)
            note.setWordWrap(True)
            note.setObjectName("hint")
            box.addWidget(QLabel("Title"))
            box.addWidget(self.title)
            box.addWidget(QLabel("Description"))
            box.addWidget(self.description)
            box.addWidget(note)
        self.error = QLabel("")
        self.error.setObjectName("wizardNote")
        box.addWidget(self.error)
        ok_cancel = QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        buttons = QDialogButtonBox(ok_cancel)
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)

    def values(self) -> dict:
        out = {"title": self.title.text().strip(), "description": self.description.toPlainText().strip()}
        if self.kind in (ItemKind.TEXT, ItemKind.QUOTE):
            out["text"] = self.text.toPlainText().strip()
        return out

    def _ok(self) -> None:
        if self.kind in (ItemKind.TEXT, ItemKind.QUOTE) and not self.values()["text"]:
            self.error.setText("Write something first.")
            return
        self.accept()


class LibraryScreen(Screen):
    title = "Library"
    subtitle = "Your photos, videos, texts and quotes, in queues. Each queue posts from the top."

    def __init__(self, store, ctx: AppContext | None = None, parent: QWidget | None = None):
        super().__init__(store, ctx, parent)
        self.queue_id: int | None = None
        self.adding = 0
        self._icons: dict[str, QIcon] = {}
        self._making: set[str] = set()
        self._tiles = {k: _tile(k) for k in ItemKind}

        split = QSplitter()
        split.setChildrenCollapsible(False)
        # left: queues
        left = QWidget()
        lbox = QVBoxLayout(left)
        lbox.setContentsMargins(0, 0, 8, 0)
        lbox.addWidget(label("Queues", "section"))
        self.queues = QListWidget()
        self.queues.setObjectName("queueList")
        self.queues.setWordWrap(True)
        self.queues.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.queues.currentItemChanged.connect(self._queue_picked)
        lbox.addWidget(self.queues, 1)
        row = QHBoxLayout()
        self.new_queue_button = QPushButton("New queue")
        self.rename_button = QPushButton("Rename")
        self.delete_queue_button = QPushButton("Delete")
        for b in (self.new_queue_button, self.rename_button, self.delete_queue_button):
            row.addWidget(b)
        lbox.addLayout(row)
        self.new_queue_button.clicked.connect(self.new_queue)
        self.rename_button.clicked.connect(self.rename_queue)
        self.delete_queue_button.clicked.connect(self.delete_queue)
        split.addWidget(left)

        # right: the chosen queue's items
        right = QWidget()
        rbox = QVBoxLayout(right)
        rbox.setContentsMargins(8, 0, 0, 0)
        head = QHBoxLayout()
        self.queue_title = label("", "section")
        head.addWidget(self.queue_title, 1)
        self.add_files_button = QPushButton("Add photos or videos…")
        self.add_text_button = QPushButton("Add text…")
        self.add_quote_button = QPushButton("Add quote…")
        for b in (self.add_files_button, self.add_text_button, self.add_quote_button):
            head.addWidget(b)
        rbox.addLayout(head)
        self.add_files_button.clicked.connect(self.pick_and_add)
        self.add_text_button.clicked.connect(lambda: self.add_written(ItemKind.TEXT))
        self.add_quote_button.clicked.connect(lambda: self.add_written(ItemKind.QUOTE))

        self.hint = label("", "hint")
        rbox.addWidget(self.hint)
        self.items = ItemList()
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.items.files_dropped.connect(self.add_files)
        self.items.order_changed.connect(self._save_order)
        self.items.itemDoubleClicked.connect(lambda _i: self.edit_item())
        self.items.currentItemChanged.connect(lambda *_: self._update_buttons())
        rbox.addWidget(self.items, 3)
        tools = QHBoxLayout()
        self.up_button = QPushButton("Move up")
        self.down_button = QPushButton("Move down")
        self.edit_button = QPushButton("Edit…")
        self.preview_button = QPushButton("Preview…")
        self.preview_button.setToolTip("See how it will look on Facebook, and what the app changes first")
        self.delete_item_button = QPushButton("Delete")
        for b in (self.up_button, self.down_button, self.edit_button, self.preview_button,
                  self.delete_item_button):
            tools.addWidget(b)
        tools.addStretch(1)
        self.status = label("", "hint")
        tools.addWidget(self.status)
        rbox.addLayout(tools)
        self.up_button.clicked.connect(lambda: self.move(-1))
        self.down_button.clicked.connect(lambda: self.move(1))
        self.edit_button.clicked.connect(self.edit_item)
        self.preview_button.clicked.connect(self.preview_item)
        self.delete_item_button.clicked.connect(lambda: self.delete_item(self.items))

        used_head = QHBoxLayout()
        self.used_toggle = QPushButton("Show already posted")
        self.used_toggle.setCheckable(True)
        self.used_toggle.toggled.connect(self._toggle_used)
        used_head.addWidget(self.used_toggle)
        used_head.addStretch(1)
        self.delete_used_button = QPushButton("Delete from list")
        self.delete_used_button.clicked.connect(lambda: self.delete_item(self.used))
        used_head.addWidget(self.delete_used_button)
        rbox.addLayout(used_head)
        self.used = QListWidget()
        self.used.setObjectName("usedList")
        self.used.setIconSize(QSize(56, 56))
        self.used.setWordWrap(True)
        self.used.currentItemChanged.connect(lambda *_: self._update_buttons())
        rbox.addWidget(self.used, 1)
        split.addWidget(right)
        split.setSizes([300, 700])
        self.layout_.addWidget(split, 1)
        set_empty_hint(self.queues, "No queues yet.\nClick “New queue” below: for example "
                                    "“Motivation” or “Product photos”.")
        set_empty_hint(self.used, "Nothing posted from this queue yet.")
        tab_order(self.queues, self.new_queue_button, self.rename_button, self.delete_queue_button,
                  self.items, self.up_button, self.down_button, self.edit_button, self.preview_button,
                  self.delete_item_button, self.add_files_button, self.add_text_button,
                  self.add_quote_button, self.used_toggle, self.delete_used_button, self.used)
        self._keys()
        self._toggle_used(False)
        self.refresh()

    def _keys(self) -> None:
        bind(self, "Ctrl+N", self.new_queue_button)
        bind(self, "Ctrl+O", self.add_files_button)
        bind(self, "Ctrl+T", self.add_text_button)
        bind(self, "Ctrl+Shift+T", self.add_quote_button)
        for key in ("Return", "Enter", "F2"):
            bind(self.items, key, self.edit_button, only_when_focused=True)
        bind(self.queues, "F2", self.rename_button, only_when_focused=True)
        bind(self.items, "Space", self.preview_button, only_when_focused=True)
        bind(self.items, "Ctrl+Up", self.up_button, only_when_focused=True)
        bind(self.items, "Ctrl+Down", self.down_button, only_when_focused=True)
        bind(self.items, "Delete", self.delete_item_button, only_when_focused=True)
        bind(self.used, "Delete", self.delete_used_button, only_when_focused=True)
        bind(self.queues, "Delete", self.delete_queue_button, only_when_focused=True)

    # loading ------------------------------------------------------------------------
    def refresh(self) -> None:
        keep = self.queue_id
        self.queues.blockSignals(True)
        self.queues.clear()
        for qid, name in self.store.list_queues():
            counts = counts_text(self.store.queue_counts(qid))
            it = QListWidgetItem(f"{name}\n{counts}")
            it.setToolTip(f"{name}: {counts}")
            it.setData(ID, qid)
            self.queues.addItem(it)
        ids = [self.queues.item(i).data(ID) for i in range(self.queues.count())]
        if keep not in ids:
            keep = ids[0] if ids else None
        if keep is not None:
            self.queues.setCurrentRow(ids.index(keep))   # quietly: reloading isn't picking a queue
        self.queues.blockSignals(False)
        if keep != self.queue_id:
            self.status.setText("")
        self.queue_id = keep
        self._load_items()

    def _queue_picked(self, current, _previous) -> None:
        new = current.data(ID) if current else None
        if new != self.queue_id:
            self.status.setText("")              # messages belong to the queue they were about
        self.queue_id = new
        self._load_items()

    def _queue_name(self) -> str:
        return dict(self.store.list_queues()).get(self.queue_id, "")

    def _load_items(self, select: int | None = None) -> None:
        self.items.clear()
        self.used.clear()
        has_queue = self.queue_id is not None
        for b in (self.add_files_button, self.add_text_button, self.add_quote_button, self.rename_button,
                  self.delete_queue_button, self.used_toggle):
            b.setEnabled(has_queue)
        if not has_queue:
            self.queue_title.setText("")
            self.hint.setText("")
            set_empty_hint(self.items, "Make a queue first; then add photos, videos, texts and quotes here.")
            self._update_buttons()
            return
        self.queue_title.setText(self._queue_name())
        waiting = self.store.list_items(self.queue_id)
        for n, item in enumerate(waiting, 1):
            row = QListWidgetItem(f"{n}.  {describe(item)}")
            row.setData(ID, item.id)
            row.setIcon(self._icon_for(item, row))
            self.items.addItem(row)
            if item.id == select:
                self.items.setCurrentItem(row)
        set_empty_hint(self.items, "Nothing waiting in this queue.\nDrag photos and videos here from "
                                   "File Explorer, or use the buttons above.")
        self.hint.setText("" if not waiting else
                          "Posted from the top. Drag to reorder, double-click to edit, or drop more "
                          "files here.")
        used = self.store.used_items(self.queue_id)
        for item in used:
            when = datetime.fromisoformat(item.used_at).astimezone() if item.used_at else None
            row = QListWidgetItem(describe(item) + (f"\nPosted {when:%a %d %b %Y}" if when else ""))
            row.setData(ID, item.id)
            row.setForeground(QColor("#8a94a3"))
            row.setIcon(self._icon_for(item, row))
            self.used.addItem(row)
        self.used_toggle.setText(f"{'Hide' if self.used_toggle.isChecked() else 'Show'} already posted "
                                 f"({len(used)})")
        self._update_buttons()

    def _icon_for(self, item: Item, row: QListWidgetItem) -> QIcon:
        if item.kind in (ItemKind.TEXT, ItemKind.QUOTE) or not item.file_path:
            return self._tiles[item.kind]
        row.setData(FILE, item.file_path)
        cached = self._icons.get(item.file_path)
        if cached is not None:
            return cached
        path = item.file_path
        if path not in self._making:             # one request per file, however often the list reloads
            self._making.add(path)
            run_in_background(lambda: thumbnail(Path(path)),
                              lambda out: self._thumb_ready(path, out),
                              lambda _e: self._making.discard(path))   # no thumbnail: the tile stays
        return self._tiles[item.kind]

    def _thumb_ready(self, file_path: str, out: Path) -> None:
        self._making.discard(file_path)
        icon = QIcon(square(QPixmap(str(out))))
        self._icons[file_path] = icon
        for lst in (self.items, self.used):
            for i in range(lst.count()):
                if lst.item(i).data(FILE) == file_path:
                    lst.item(i).setIcon(icon)

    def _update_buttons(self) -> None:
        row = self.items.currentRow()
        picked = self.items.currentItem() is not None
        self.up_button.setEnabled(picked and row > 0)
        self.down_button.setEnabled(picked and row < self.items.count() - 1)
        self.edit_button.setEnabled(picked)
        self.preview_button.setEnabled(picked)
        self.delete_item_button.setEnabled(picked)
        self.delete_used_button.setEnabled(self.used.isVisible() and self.used.currentItem() is not None)

    def _toggle_used(self, shown: bool) -> None:
        self.used.setVisible(shown)
        self.delete_used_button.setVisible(shown)
        if self.queue_id is not None:
            n = self.used.count()
            self.used_toggle.setText(f"{'Hide' if shown else 'Show'} already posted ({n})")
        self._update_buttons()

    # queues -------------------------------------------------------------------------
    def new_queue(self) -> None:
        name = self.ask_text("New queue", "Name of the new queue (for example “Motivation”):")
        if name is None:
            return
        name = name.strip()
        if not name:
            self.tell("New queue", "Give the queue a name.")
            return
        if self.store.find_queue(name) is not None:
            self.tell("New queue", f"There's already a queue called “{name}”.")
            return
        self.queue_id = self.store.add_queue(name)
        self.status.setText("")
        log.info("queue %s added", name)
        self.refresh()

    def rename_queue(self) -> None:
        if self.queue_id is None:
            return
        old = self._queue_name()
        name = self.ask_text("Rename queue", "New name:", old)
        if name is None or name.strip() == old:
            return
        try:
            self.store.rename_queue(self.queue_id, name)
        except ValueError as e:
            self.tell("Rename queue", plain_error(e))
            return
        self.refresh()

    def delete_queue(self) -> None:
        if self.queue_id is None:
            return
        name = self._queue_name()
        waiting = len(self.store.list_items(self.queue_id))
        slots = len(self.store.queue_slots(self.queue_id))
        text = f"Delete the queue “{name}” and the {waiting} item(s) waiting in it?"
        if slots:
            text += (f"\n\n{slots} weekly posting time(s) post from this queue. They will be deleted "
                     "too.")
        text += "\n\nWhat was already posted stays on Facebook and in the history."
        if not self.ask("Delete queue", text):
            return
        for path in self.store.delete_queue(self.queue_id):
            forget_file(self.store, path)
        log.info("queue %s deleted", name)
        self.queue_id = None
        self.status.setText("")
        self.refresh()

    # adding -------------------------------------------------------------------------
    def pick_files(self) -> list[Path]:
        names, _ = QFileDialog.getOpenFileNames(self, "Add photos or videos", str(Path.home()), FILE_FILTER)
        return [Path(n) for n in names]

    def pick_and_add(self) -> None:
        files = self.pick_files()
        if files:
            self.add_files(files)

    def add_files(self, files: list[Path]) -> None:
        if self.queue_id is None:
            self.tell("Add files", "Make a queue first (“New queue” on the left).")
            return
        files = media_in([Path(f) for f in files])
        if not files:
            self.status.setText("No photos or videos found there.")
            return
        queue_id = self.queue_id
        self.adding += 1
        self.status.setText(f"Adding {len(files)} file(s)…")

        def copy_all() -> tuple[list[Path], list[str]]:
            done, problems = [], []
            for f in files:
                try:
                    done.append(copy_in(f))
                except (LibraryError, OSError) as e:
                    problems.append(plain_error(e))
            return done, problems

        run_in_background(copy_all, lambda result: self._copied(queue_id, *result), self._copy_failed)

    def _copied(self, queue_id: int, done: list[Path], problems: list[str]) -> None:
        self.adding -= 1
        if queue_id not in dict(self.store.list_queues()):
            self.status.setText("The queue was deleted while adding.")
            return
        for dest in done:
            self.store.add_item(kind_of(dest), file_path=str(dest), queue_id=queue_id)
        log.info("added %d file(s) to queue %s", len(done), queue_id)
        msg = f"Added {len(done)}." if done else "Nothing added."
        if problems:
            more = "…" if len(problems) > 3 else ""
            msg += f" Skipped {len(problems)}: " + "; ".join(problems[:3]) + more
        self.status.setText(msg)
        self.refresh()

    def _copy_failed(self, error: BaseException) -> None:
        self.adding -= 1
        self.status.setText(f"Couldn't add the files. {plain_error(error)}")

    def add_written(self, kind: ItemKind) -> None:
        if self.queue_id is None:
            return
        values = self.item_dialog(kind)
        if values is None:
            return
        new = self.store.add_item(kind, text=values["text"], title=values["title"],
                                  description=values["description"], queue_id=self.queue_id)
        self.status.setText(f"Added a {NAMES[kind]}.")
        self.refresh()
        self._load_items(select=new)

    def item_dialog(self, kind: ItemKind, item: Item | None = None) -> dict | None:
        """Shows the add / edit dialog; returns its values, or None if cancelled."""
        d = ItemDialog(self, kind, item)
        return d.values() if d.exec() == QDialog.DialogCode.Accepted else None

    # changing items ---------------------------------------------------------------------
    def _current_id(self, lst: QListWidget) -> int | None:
        it = lst.currentItem()
        return it.data(ID) if it else None

    def edit_item(self) -> None:
        item_id = self._current_id(self.items)
        item = self.store.get_item(item_id) if item_id is not None else None
        if item is None:
            return
        values = self.item_dialog(item.kind, item)
        if values is None:
            return
        self.store.update_item(item.id, **values)
        self._load_items(select=item.id)

    def preview_item(self) -> None:
        item_id = self._current_id(self.items)
        item = self.store.get_item(item_id) if item_id is not None else None
        if item is None:
            return
        self.show_preview(item, self._usual_type(item))

    def _usual_type(self, item: Item) -> PostType | None:
        """How this queue's weekly slots post it, so the preview starts there."""
        for slot in self.store.list_slots():
            if slot.queue_id == item.queue_id and item.kind in COMPATIBLE[slot.post_type]:
                return slot.post_type
        return None

    def _page_name(self) -> str:
        pages = [p for p in self.store.list_pages() if p.enabled] or self.store.list_pages()
        return pages[0].name if len(pages) == 1 else ""

    def show_preview(self, item: Item, post_type: PostType | None) -> None:
        """Opens the Preview window (tests replace this)."""
        PreviewDialog(self, item, post_type, page_name=self._page_name()).exec()

    def move(self, step: int) -> None:
        item_id = self._current_id(self.items)
        if item_id is None:
            return
        self.store.move_item(item_id, self.items.currentRow() + step)
        self._load_items(select=item_id)

    def _save_order(self) -> None:
        if self.queue_id is None:
            return
        order = [self.items.item(i).data(ID) for i in range(self.items.count())]
        current = self._current_id(self.items)
        self.store.set_order(self.queue_id, order)
        self._load_items(select=current)

    def delete_item(self, lst: QListWidget) -> None:
        item_id = self._current_id(lst)
        item = self.store.get_item(item_id) if item_id is not None else None
        if item is None:
            return
        if self.store.item_busy(item.id):
            self.tell("Delete", "This one is being posted right now, or is planned as a one-off post. "
                                "Try again later, or cancel the one-off post first.")
            return
        what = describe(item).split("\n")[0]
        note = ("" if lst is self.items else
                "\n\nIt stays on Facebook; it is only removed from this list.")
        if not self.ask("Delete", f"Delete this from the queue?\n\n{what}{note}"):
            return
        self.store.delete_item(item.id)
        forget_file(self.store, item.file_path)
        self.refresh()
