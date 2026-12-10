"""Upcoming screen: the next 14 days, day by day, and what was posted recently.

Each planned post can be skipped (that one time only), posted now, edited or previewed. Below,
recent posts link to Facebook; failures and skips say why.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from itposts.app.base import Screen, label, set_empty_hint, tab_order
from itposts.app.context import AppContext
from itposts.app.engine import PAUSED_KEY
from itposts.app.keys import bind
from itposts.app.library_screen import describe
from itposts.app.preview_dialog import PreviewDialog
from itposts.app.schedule import FixedDialog, SlotDialog, edit_fixed_post, edit_slot
from itposts.db import PostType
from itposts.library import forget_file
from itposts.log import get_logger
from itposts.planner import Planned, plan_ahead
from itposts.preview import LABELS
from itposts.scheduler import SKIPPED_BY_YOU, post_now, skip_occurrence, undo_skip

log = get_logger()

KEY = Qt.ItemDataRole.UserRole
DAYS = 14
SKIP_NOTES = {"queue empty": "its queue had nothing left for it", "missed": "the PC was off or asleep",
              "all Pages switched off": "all its Pages were switched off", SKIPPED_BY_YOU: "you skipped it"}


def facebook_url(fb_post_id: str) -> str:
    """Facebook opens posts, photos and videos by their id."""
    return f"https://www.facebook.com/{fb_post_id}"


def day_title(d, today) -> str:
    if d == today:
        return f"Today, {d:%a %d %b}"
    if d == today + timedelta(days=1):
        return f"Tomorrow, {d:%a %d %b}"
    return f"{d:%A %d %B}"


def _slot_name(slot) -> str:
    return slot.name or f"{LABELS[slot.post_type]} at {slot.time}"


def _tree(headers: list[str]) -> QTreeWidget:
    t = QTreeWidget()
    t.setColumnCount(len(headers))
    t.setHeaderLabels(headers)
    t.setRootIsDecorated(False)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.setWordWrap(True)
    t.setUniformRowHeights(False)
    t.setObjectName("upcomingTree")
    t.header().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    t.header().setStretchLastSection(True)
    return t


class UpcomingScreen(Screen):
    title = "Upcoming"
    subtitle = "The next two weeks, and what was posted recently."

    check_now_requested = Signal()      # after "Post now": the window asks the engine to check at once

    def __init__(self, store, ctx: AppContext | None = None, parent: QWidget | None = None):
        super().__init__(store, ctx, parent)
        self.now = datetime.now                  # tests replace this
        self.rows: dict[str, Planned | dict] = {}
        self.note = label("", "wizardNote")
        self.layout_.addWidget(self.note)

        head = QHBoxLayout()
        head.addWidget(label("Next 14 days", "section"), 1)
        self.skip_button = QPushButton("Skip this one")
        self.undo_button = QPushButton("Undo skip")
        self.post_now_button = QPushButton("Post now")
        self.edit_button = QPushButton("Edit…")
        self.preview_button = QPushButton("Preview…")
        for b in (self.skip_button, self.undo_button, self.post_now_button, self.edit_button,
                  self.preview_button):
            head.addWidget(b)
        self.layout_.addLayout(head)
        self.plan = _tree(["Time", "Post type", "What", "Pages", "From", "Notes"])
        self.layout_.addWidget(self.plan, 3)
        self.status = label("", "hint")
        self.layout_.addWidget(self.status)

        self.layout_.addWidget(label("Recently", "section"))
        self.recent = _tree(["When", "Post type", "What", "Page", "Result"])
        self.recent.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.layout_.addWidget(self.recent, 2)

        self.skip_button.clicked.connect(self.skip)
        self.undo_button.clicked.connect(self.undo)
        self.post_now_button.clicked.connect(self.post_now)
        self.edit_button.clicked.connect(self.edit)
        self.preview_button.clicked.connect(self.preview)
        self.plan.itemSelectionChanged.connect(self._update_buttons)
        self.plan.itemDoubleClicked.connect(lambda *_: self.edit())
        set_empty_hint(self.plan, "Nothing planned in the next 14 days.\nAdd weekly posting times or a "
                                  "one-off post on the Schedule screen.")
        set_empty_hint(self.recent, "Nothing posted yet. What was posted (with a link to it on Facebook) "
                                    "and any problems show here.")
        tab_order(self.plan, self.skip_button, self.undo_button, self.post_now_button, self.edit_button,
                  self.preview_button, self.recent)
        for key in ("Return", "Enter"):
            bind(self.plan, key, self.edit_button, only_when_focused=True)
        bind(self.plan, "Space", self.preview_button, only_when_focused=True)
        bind(self.plan, "Delete", self.skip_button, only_when_focused=True)
        bind(self, "Ctrl+Z", self.undo_button)
        self.refresh()

    # dialogs (tests replace these) -------------------------------------------------
    def slot_dialog(self, slot=None) -> dict | None:
        d = SlotDialog(self, self.store, slot)
        return d.values() if d.exec() == QDialog.DialogCode.Accepted else None

    def fixed_dialog(self, fixed=None) -> dict | None:
        d = FixedDialog(self, self.store, fixed)
        return d.values() if d.exec() == QDialog.DialogCode.Accepted else None

    def show_preview(self, item, post_type: PostType) -> None:
        names = self.store.list_pages(enabled_only=True)
        PreviewDialog(self, item, post_type, page_name=names[0].name if len(names) == 1 else "").exec()

    # loading ------------------------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802 - Qt's name
        super().showEvent(event)
        self.refresh()

    def refresh(self) -> None:
        now = self.now().replace(second=0, microsecond=0)
        paused = self.store.get_state(PAUSED_KEY) == "1"
        self.note.setText("Posting is paused (see Home), so nothing below goes out until you resume."
                          if paused else "")
        self.note.setVisible(paused)
        keep = self._current_key()
        self.rows = {}
        self.plan.clear()
        rows: list[tuple[datetime, str, list[str], str]] = []   # (time, key, cells, kind)

        for job in self.store.active_jobs():
            key = job["job_key"]
            waits = [r for r in self.store.job_pages(key) if r["status"] == "waiting"]
            retry = [r for r in waits if r["next_try_at"] and datetime.fromisoformat(r["next_try_at"]) > now]
            if retry:
                at = min(datetime.fromisoformat(r["next_try_at"]) for r in retry)
                why = retry[0]["error"] or ""
                note = f"Trying again at {at:%H:%M}" + (f": {why}" if why else "")
            else:
                note = "Posting now…"
            self.rows[key] = {"job": key}
            rows.append((datetime.fromisoformat(job["due_at"]), key,
                         self._job_cells(job, note), "active"))

        slots = {sl.id: sl for sl in self.store.list_slots()}
        for p in plan_ahead(self.store, now, now + timedelta(days=DAYS)):
            self.rows[p.key] = p
            what = describe(p.item).split("\n")[0] if p.item else "Nothing left in its queue"
            source = "one-off post" if p.source == "fixed" else _slot_name(slots[p.source_id])
            rows.append((p.at, p.key, [f"{p.at:%H:%M}", LABELS[p.post_type], what,
                                       ", ".join(p.pages) or "(no Page switched on)", source,
                                       "; ".join(p.notes)], "plan"))

        for job in self.store.skipped_jobs(SKIPPED_BY_YOU, now):
            key = job["job_key"]
            self.rows[key] = {"skipped": key}
            rows.append((datetime.fromisoformat(job["due_at"]), key,
                         self._job_cells(job, "Skipped by you"), "skipped"))

        rows.sort(key=lambda r: (r[0], r[1]))
        days: dict = {}
        for at, key, cells, kind in rows:
            day = at.date()
            if day not in days:
                head = QTreeWidgetItem([day_title(day, now.date())])
                f = head.font(0)
                f.setBold(True)
                head.setFont(0, f)
                head.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self.plan.addTopLevelItem(head)
                head.setFirstColumnSpanned(True)
                head.setExpanded(True)
                days[day] = head
            row = QTreeWidgetItem(cells)
            row.setData(0, KEY, key)
            if kind != "plan":
                for c in range(len(cells)):
                    row.setForeground(c, Qt.GlobalColor.gray)
            if kind == "plan" and (cells[5] or self.rows[key].item is None):
                row.setForeground(5, Qt.GlobalColor.darkYellow)
            days[at.date()].addChild(row)
            if key == keep:
                row.setSelected(True)
        self.plan.setRootIsDecorated(False)
        self._load_recent(now)
        self._update_buttons()

    def _job_cells(self, job, note: str) -> list[str]:
        item = self.store.get_item(job["item_id"]) if job["item_id"] is not None else None
        pages = {p.id: p.name for p in self.store.list_pages()}
        names = ", ".join(pages.get(r["page_id"], "?") for r in self.store.job_pages(job["job_key"]))
        what = describe(item).split("\n")[0] if item else ""
        if job["source"] == "slot":
            slot = self.store.get_slot(job["source_id"])
            source = _slot_name(slot) if slot else ""
        else:
            source = "one-off post"
        due = datetime.fromisoformat(job["due_at"])
        return [f"{due:%H:%M}", LABELS[PostType(job["post_type"])], what, names, source, note]

    def _load_recent(self, now: datetime) -> None:
        self.recent.clear()
        pages = {p.id: p.name for p in self.store.list_pages()}
        for job in self.store.recent_jobs(now):
            item = self.store.get_item(job["item_id"]) if job["item_id"] is not None else None
            what = describe(item).split("\n")[0] if item else ""
            when = f"{datetime.fromisoformat(job['due_at']):%a %d %b, %H:%M}"
            ptype = LABELS[PostType(job["post_type"])]
            if job["status"] == "skipped":
                why = SKIP_NOTES.get(job["note"], job["note"])
                self._recent_row([when, ptype, what, "", f"Skipped: {why}"])
                continue
            for r in self.store.job_pages(job["job_key"]):
                name = pages.get(r["page_id"], "?")
                if r["status"] == "posted":
                    row = self._recent_row([when, ptype, what, name, ""])
                    link = QLabel(f'Posted · <a href="{facebook_url(r["fb_post_id"])}">open on Facebook</a>')
                    link.setOpenExternalLinks(True)
                    link.setToolTip(facebook_url(r["fb_post_id"]))
                    self.recent.setItemWidget(row, 4, link)
                    row.setData(4, KEY, facebook_url(r["fb_post_id"]))
                elif r["status"] == "failed":
                    why = r["error"] or "unknown problem"
                    row = self._recent_row([when, ptype, what, name, f"Failed: {why}"])
                    row.setForeground(4, Qt.GlobalColor.red)
                else:
                    self._recent_row([when, ptype, what, name, f"Skipped: {r['error'] or 'not posted'}"])

    def _recent_row(self, cells: list[str]) -> QTreeWidgetItem:
        row = QTreeWidgetItem(cells)
        self.recent.addTopLevelItem(row)
        return row

    # selection ----------------------------------------------------------------------
    def _current_key(self) -> str | None:
        items = self.plan.selectedItems()
        return items[0].data(0, KEY) if items else None

    def selected(self) -> Planned | dict | None:
        key = self._current_key()
        return self.rows.get(key) if key else None

    def select(self, key: str) -> None:
        for i in range(self.plan.topLevelItemCount()):
            head = self.plan.topLevelItem(i)
            for j in range(head.childCount()):
                if head.child(j).data(0, KEY) == key:
                    self.plan.setCurrentItem(head.child(j))
                    return

    def _update_buttons(self) -> None:
        sel = self.selected()
        plan = sel if isinstance(sel, Planned) else None
        self.skip_button.setEnabled(plan is not None)
        self.post_now_button.setEnabled(plan is not None and plan.item is not None)
        self.edit_button.setEnabled(plan is not None)
        self.preview_button.setEnabled(plan is not None and plan.item is not None)
        self.undo_button.setEnabled(isinstance(sel, dict) and "skipped" in sel)
        self.skip_button.setText("Cancel this post" if plan is not None and plan.source == "fixed"
                                 else "Skip this one")

    # actions ------------------------------------------------------------------------
    def _what(self, p: Planned) -> str:
        what = describe(p.item).split("\n")[0] if p.item else "nothing (its queue is empty)"
        return f"{LABELS[p.post_type]} of {p.at:%a %d %b at %H:%M}: {what}"

    def skip(self) -> None:
        p = self.selected()
        if not isinstance(p, Planned):
            return
        if p.source == "fixed":
            question = f"Cancel this one-off post?\n\n{self._what(p)}"
        else:
            question = (f"Skip this one time?\n\n{self._what(p)}\n\nThe weekly time stays, and the content "
                        "stays at the top of its queue for the next time. You can undo this.")
        if not self.ask("Skip", question):
            return
        try:
            path = skip_occurrence(self.store, p.source, p.source_id, p.at)
        except ValueError as e:
            self.tell("Skip", f"Couldn't skip it: {e}.")
        else:
            forget_file(self.store, path)
            log.info("skipped %s", p.key)
            self.status.setText("Skipped." if p.source == "slot" else "Cancelled.")
        self.refresh()
        self.select(p.key)

    def undo(self) -> None:
        sel = self.selected()
        if not (isinstance(sel, dict) and "skipped" in sel):
            return
        key = sel["skipped"]
        try:
            undo_skip(self.store, key, self.now())
        except ValueError as e:
            self.tell("Undo skip", f"Couldn't undo it: {e}.")
        else:
            log.info("skip undone: %s", key)
            self.status.setText("It will be posted again.")
        self.refresh()
        self.select(key)

    def post_now(self) -> None:
        p = self.selected()
        if not isinstance(p, Planned) or p.item is None:
            return
        later = "" if p.source == "fixed" else f"\n\nNothing more is posted at {p.at:%a %d %b %H:%M}."
        pages = ", ".join(p.pages) or "its Pages"
        if not self.ask("Post now", f"Post this to {pages} now?\n\n{self._what(p)}{later}"):
            return
        try:
            post_now(self.store, p.source, p.source_id, p.at, p.item.id, self.now())
        except ValueError as e:
            self.tell("Post now", f"Couldn't post it now: {e}.")
            self.refresh()
            return
        log.info("posting %s now", p.key)
        paused = self.store.get_state(PAUSED_KEY) == "1"
        self.status.setText("Waiting: posting is paused. It goes out when you resume (Home)." if paused else
                            "Posting it now. It moves to “Recently” when done (usually within a minute).")
        self.check_now_requested.emit()
        self.refresh()

    def edit(self) -> None:
        p = self.selected()
        if not isinstance(p, Planned):
            return
        changed = edit_slot(self, p.source_id) if p.source == "slot" else edit_fixed_post(self, p.source_id)
        if changed:
            self.status.setText("Saved. Every time of this weekly slot changes." if p.source == "slot"
                                else "Saved.")
        self.refresh()

    def preview(self) -> None:
        p = self.selected()
        if isinstance(p, Planned) and p.item is not None:
            self.show_preview(p.item, p.post_type)
