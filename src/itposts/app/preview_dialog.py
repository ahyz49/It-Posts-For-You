"""The Preview window: one item, posted as the chosen type, shown as it will appear.

The preview is made in the background (photos are fixed and quote cards drawn exactly as when
posting; videos give one shaped frame), so the window stays responsive. Its files go into a
folder of their own, removed when the window closes.
"""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from itposts import paths
from itposts.app.background import run_in_background
from itposts.app.base import label
from itposts.app.errors import plain_error
from itposts.cli_plan import prepare_options
from itposts.db import Item, PostType
from itposts.log import get_logger
from itposts.preview import KIND_NAMES, LABELS, Preview, choices, clean_old, length_text, make_preview

log = get_logger()

BOX = QSize(380, 560)          # the picture is scaled to fit this


def preview_root() -> Path:
    return paths.media_dir() / "preview"


class PreviewDialog(QDialog):
    def __init__(self, parent: QWidget | None, item: Item, post_type: PostType | None = None, *,
                 page_name: str = "", options: Callable[[], dict] = prepare_options,
                 root: Path | None = None):
        super().__init__(parent)
        self.item, self.options = item, options
        self.preview: Preview | None = None
        self.error_text = ""
        self._gen = 0
        self.pending = 0             # previews still being made (older ones included)
        self._closed = False
        root = root or preview_root()
        root.mkdir(parents=True, exist_ok=True)
        clean_old(root)
        self.work = Path(tempfile.mkdtemp(prefix="preview-", dir=root))

        self.setWindowTitle("Preview")
        self.setMinimumWidth(820)
        box = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Post it as:"))
        self.types = QComboBox()
        for t in choices(item.kind):
            self.types.addItem(LABELS[t], t)
        if post_type is not None and self.types.findData(post_type) >= 0:
            self.types.setCurrentIndex(self.types.findData(post_type))
        top.addWidget(self.types)
        top.addStretch(1)
        if item.file_path:
            top.addWidget(label(f"{KIND_NAMES[item.kind].capitalize()}: {Path(item.file_path).name}", "hint"))
        box.addLayout(top)

        body = QHBoxLayout()
        card = QFrame()
        card.setObjectName("postCard")
        cbox = QVBoxLayout(card)
        cbox.setContentsMargins(14, 12, 14, 12)
        self.page_label = label(page_name or "Your Page", "pageName")
        cbox.addWidget(self.page_label)
        self.video_title = label("", "postTitle")
        cbox.addWidget(self.video_title)
        self.text = label("", "postText")
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        cbox.addWidget(self.text)
        self.picture = QLabel()
        self.picture.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        self.picture.setMinimumSize(BOX)
        cbox.addWidget(self.picture)
        cbox.addStretch(1)                       # a short text post stays at the top, as on Facebook
        body.addWidget(card, 3)

        side = QVBoxLayout()
        self.facts_title = label("As posted", "section")
        side.addWidget(self.facts_title)
        self.picture_note = label("", "postText")
        side.addWidget(self.picture_note)
        side.addWidget(label("What the app changes before posting", "section"))
        self.changes = label("", "postText")
        side.addWidget(self.changes)
        self.notes = label("", "hint")
        side.addWidget(self.notes)
        side.addStretch(1)
        body.addLayout(side, 2)
        box.addLayout(body, 1)

        self.busy = label("Making the preview…", "hint")
        box.addWidget(self.busy)
        self.error = label("", "wizardNote")
        box.addWidget(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)

        self.types.currentIndexChanged.connect(lambda _i: self.make())
        self.make()

    @property
    def post_type(self) -> PostType:
        return self.types.currentData()

    @property
    def working(self) -> bool:
        return self.busy.isVisibleTo(self)

    def make(self) -> None:
        """Start a preview for the chosen post type; an older one still running is ignored."""
        self._gen += 1
        gen, item, post_type, out = self._gen, self.item, self.post_type, self.work / str(self.post_type)
        options = self.options

        def build() -> tuple[Preview, QImage | None]:
            p = make_preview(item, post_type, out, **options())
            if p.picture is None:
                return p, None
            img = QImage(str(p.picture))      # QImage (unlike QPixmap) may be made off the window's thread
            if not img.isNull():
                img = img.scaled(BOX, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
            return p, img

        self.busy.setVisible(True)
        self.error.setText("")
        self.pending += 1
        run_in_background(build, lambda r: self._done(gen, *r), lambda e: self._failed(gen, e))

    def _done(self, gen: int, p: Preview, img: QImage | None) -> None:
        self.pending -= 1
        if self._closed:
            shutil.rmtree(self.work, ignore_errors=True)
            return
        if gen != self._gen:
            return
        self.busy.setVisible(False)
        self.preview, self.error_text = p, ""
        self.video_title.setText(p.video_title)
        self.video_title.setVisible(bool(p.video_title))
        self.text.setText(p.text)
        self.text.setVisible(bool(p.text))
        if img is None or img.isNull():
            self.picture.clear()
            self.picture.setVisible(img is not None)
        else:
            self.picture.setPixmap(QPixmap.fromImage(img))
            self.picture.setVisible(True)
        facts = []
        if p.size:
            facts.append(f"Size: {p.size[0]} × {p.size[1]}")
        if p.seconds:
            facts.append(f"Length: {length_text(p.seconds)}")
        self.picture_note.setText("\n".join(facts))
        self.facts_title.setVisible(bool(facts))
        self.picture_note.setVisible(bool(facts))
        bullets = "\n".join(f"•  {c[0].upper()}{c[1:]}." for c in p.changes)
        self.changes.setText(bullets or "Nothing: it's posted just as it is.")
        self.notes.setText("\n".join(p.notes))

    def _failed(self, gen: int, e: BaseException) -> None:
        self.pending -= 1
        if self._closed:
            shutil.rmtree(self.work, ignore_errors=True)
            return
        if gen != self._gen:
            return
        self.busy.setVisible(False)
        self.preview = None
        self.error_text = plain_error(e)
        self.picture.clear()
        self.video_title.setVisible(False)
        self.text.setVisible(False)
        self.picture_note.setText("")
        self.facts_title.setVisible(False)
        self.changes.setText("")
        self.notes.setText("")
        self.error.setText(f"Can't show this as a {LABELS[self.post_type]}. {self.error_text}")

    def done(self, result: int) -> None:  # every way of closing ends here
        self._closed = True
        shutil.rmtree(self.work, ignore_errors=True)
        super().done(result)
