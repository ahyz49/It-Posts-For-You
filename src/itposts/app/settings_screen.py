"""Settings screen: the quote-card look (with a live preview), start with Windows, pop-ups,
inviting friends, about.

Every change is saved at once to settings.json; nothing secret is kept there.
"""

from __future__ import annotations

import io
import sys
from dataclasses import replace
from pathlib import Path

import shiboken6
from PySide6.QtCore import QStandardPaths, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from itposts import APP_NAME, __version__, license, paths, startup
from itposts.app.activity import open_folder
from itposts.app.background import run_in_background
from itposts.app.base import Screen, label
from itposts.app.context import AppContext
from itposts.app.errors import plain_error
from itposts.cards import Brand, quote_seed, render_quote
from itposts.cli_plan import backgrounds
from itposts.log import get_logger

log = get_logger()

SAMPLE = "Small steps every day add up to big results."
PREVIEW_HEIGHT = 420
BRAND_FIELDS = ("brand_monogram", "brand_name", "brand_watermark")


def card_image(brand: Brand) -> QImage:
    """The sample quote card, as a QImage (safe to make off the window's thread)."""
    img = render_quote(SAMPLE, brand=brand, backgrounds=backgrounds(), index=quote_seed(SAMPLE))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=88)
    q = QImage.fromData(buf.getvalue())
    return q.scaledToHeight(PREVIEW_HEIGHT, Qt.TransformationMode.SmoothTransformation)


def notices_file() -> Path:
    """The installed app's THIRD-PARTY-NOTICES.txt; when run from Python, a fresh one is made."""
    bundled = Path(getattr(sys, "_MEIPASS", "")) / "THIRD-PARTY-NOTICES.txt"
    if getattr(sys, "frozen", False) and bundled.exists():
        return bundled
    from itposts import notices

    return notices.write(paths.app_dir() / "THIRD-PARTY-NOTICES.txt")


class SettingsScreen(Screen):
    title = "Settings"
    subtitle = "How quote cards look, starting with Windows, and pop-ups. Changes are saved at once."

    shortcuts_requested = Signal()     # "Keyboard shortcuts": the window shows the list
    update_check_requested = Signal()  # "Check now": the window asks the update watcher

    def __init__(self, store, ctx: AppContext | None = None, parent: QWidget | None = None):
        super().__init__(store, ctx, parent)
        self._gen = 0
        self.rendering = 0
        s = paths.Settings.load()

        row = QHBoxLayout()
        # left: branding
        brand = QGroupBox("Quote cards")
        bform = QFormLayout(brand)
        self.monogram = QLineEdit(s.brand_monogram)
        self.monogram.setMaxLength(3)
        self.monogram.setPlaceholderText("1–3 letters, e.g. AH")
        self.name = QLineEdit(s.brand_name)
        self.name.setPlaceholderText("e.g. Ahmad Hussain")
        self.watermark = QLineEdit(s.brand_watermark)
        self.watermark.setPlaceholderText("e.g. Follow for daily motivation")
        bform.addRow("Letters in the gold ring", self.monogram)
        bform.addRow("Name under them", self.name)
        bform.addRow("Small line at the bottom", self.watermark)
        bform.addRow(label("All optional: leave a box empty to leave that part off the card.", "hint"))
        bg = QHBoxLayout()
        self.backgrounds_button = QPushButton("Open backgrounds folder")
        self.backgrounds_note = label("", "hint")
        bg.addWidget(self.backgrounds_button)
        bg.addWidget(self.backgrounds_note, 1)
        bform.addRow(bg)
        row.addWidget(brand, 1)

        right = QVBoxLayout()
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(int(PREVIEW_HEIGHT * 1080 / 1350), PREVIEW_HEIGHT)
        right.addWidget(self.preview)
        self.preview_note = label("Preview of a quote card in the feed", "hint")
        self.preview_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        right.addWidget(self.preview_note)
        row.addLayout(right)
        self.layout_.addLayout(row)

        # running
        running = QGroupBox("Running")
        rbox = QVBoxLayout(running)
        self.start_with_windows = QCheckBox("Start with Windows (in the tray, when you sign in)")
        self.start_with_windows.setChecked(s.start_with_windows)
        rbox.addWidget(self.start_with_windows)
        self.start_note = label("Posts only go out while the app is running, so this is best left on."
                                if startup.available() else
                                "Only on Windows: this computer doesn't support it.", "hint")
        rbox.addWidget(self.start_note)
        self.start_with_windows.setEnabled(startup.available())
        self.notify_on_post = QCheckBox("Show a pop-up for every post that goes out")
        self.notify_on_post.setChecked(s.notify_on_post)
        rbox.addWidget(self.notify_on_post)
        rbox.addWidget(label("Problems (a failed post, an empty queue, a Page to reconnect) always get "
                             "a pop-up.", "hint"))
        urow = QHBoxLayout()
        self.check_updates = QCheckBox("Tell me when a new version is out (checks once a day)")
        self.check_updates.setChecked(s.check_for_updates)
        urow.addWidget(self.check_updates, 1)
        self.check_now_button = QPushButton("Check now")
        self.check_now_button.clicked.connect(self._check_now)
        urow.addWidget(self.check_now_button)
        rbox.addLayout(urow)
        self.update_note = label("", "hint")
        self.update_note.setVisible(False)
        rbox.addWidget(self.update_note)
        self.layout_.addWidget(running)

        friends = QGroupBox("Friends")
        fbox = QHBoxLayout(friends)
        self.invite_note = label("", "hint")
        self.invite_note.setWordWrap(True)
        fbox.addWidget(self.invite_note, 1)
        self.invite_button = QPushButton("Invite a friend")
        self.invite_button.setToolTip("Make a code that lets a friend connect their Page through your app")
        self.invite_button.clicked.connect(self.invite_friend)
        fbox.addWidget(self.invite_button)
        self.layout_.addWidget(friends)

        about = QGroupBox("About")
        abox = QHBoxLayout(about)
        self.version_label = QLabel(f"{APP_NAME} {__version__}\n{license.current().description}")
        abox.addWidget(self.version_label, 1)
        self.licences_button = QPushButton("Licences")
        self.licences_button.setToolTip("The software this app is built with, and its licences")
        self.licences_button.clicked.connect(lambda: self.open_file(notices_file()))
        abox.addWidget(self.licences_button)
        self.shortcuts_button = QPushButton("Keyboard shortcuts")
        self.shortcuts_button.setToolTip("F1")
        self.shortcuts_button.clicked.connect(self.shortcuts_requested.emit)
        abox.addWidget(self.shortcuts_button)
        self.report_button = QPushButton("Save a problem report")
        self.report_button.setToolTip("Saves a zip on your Desktop to send to whoever helps you. "
                                      "Nothing secret goes in it and nothing is sent by itself.")
        self.report_button.clicked.connect(self.save_report)
        abox.addWidget(self.report_button)
        self.data_button = QPushButton("Open data folder")
        self.data_button.setToolTip(str(paths.app_dir()))
        abox.addWidget(self.data_button)
        self.layout_.addWidget(about)
        self.layout_.addStretch(1)

        self._redraw = QTimer(self)               # wait for a pause in typing before redrawing
        self._redraw.setSingleShot(True)
        self._redraw.setInterval(400)
        self._redraw.timeout.connect(self.render_preview)
        for box in (self.monogram, self.name, self.watermark):
            box.textChanged.connect(self._brand_changed)
        self.start_with_windows.toggled.connect(self._start_toggled)
        self.notify_on_post.toggled.connect(lambda on: self._save(notify_on_post=on))
        self.check_updates.toggled.connect(lambda on: self._save(check_for_updates=on))
        self.backgrounds_button.clicked.connect(lambda: self.open_folder(paths.backgrounds_dir()))
        self.data_button.clicked.connect(lambda: self.open_folder(paths.app_dir()))
        self.refresh()
        self._drawn = False

    def showEvent(self, event) -> None:  # noqa: N802 - Qt's name
        super().showEvent(event)
        if not self._drawn:                       # drawn when first looked at, not at start-up
            self._drawn = True
            self.render_preview()

    def _check_now(self) -> None:
        self.check_now_button.setEnabled(False)
        self.show_update_result("Checking…")
        self.update_check_requested.emit()

    def show_update_result(self, text: str) -> None:
        self.update_note.setText(text)
        self.update_note.setVisible(True)
        self.check_now_button.setEnabled(text != "Checking…")

    # inviting a friend ----------------------------------------------------------------------
    def _invite_state(self) -> tuple[bool, str]:
        s = paths.Settings.load()
        if s.invited_by:
            return False, (f"You're using {s.invited_by}'s Facebook app. Only its owner can invite "
                           "people to it.")
        if not s.fb_app_id or not self.store.list_pages():
            return False, "Connect your Page first (Pages screen); then you can invite friends to your app."
        return True, ("Let a friend post to their own Page through your Facebook app: they get a "
                      "private code to paste into their setup window.")

    def invite_friend(self) -> None:
        ok, _ = self._invite_state()
        if not ok:
            return
        s = paths.Settings.load()
        try:
            secret = self.ctx.vault.get_app_secret()
        except Exception as e:  # noqa: BLE001 - shown in plain words
            self.tell("Invite a friend", f"Couldn't read your saved App Secret. {plain_error(e)}")
            return
        if not secret:
            self.tell("Invite a friend", "Your App Secret isn't saved on this PC. Reconnect your Page "
                      "(Pages → Reconnect) with your App ID and App Secret, then try again.")
            return
        self.show_invite(s.fb_app_id, secret, s.brand_name)

    def show_invite(self, app_id: str, secret: str, name: str) -> None:   # tests replace this
        from itposts.app.invite_dialog import InviteDialog

        InviteDialog(app_id, secret, name, self).exec()

    # problem report -------------------------------------------------------------------------
    def report_folder(self) -> Path:          # tests replace this
        desktop = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
        return Path(desktop) if desktop else Path.home()

    def save_report(self) -> None:
        from itposts import report

        try:
            out = report.build(self.store, self.report_folder(),
                               secrets=report.vault_secrets(self.ctx.vault, self.store))
        except Exception as e:  # noqa: BLE001 - shown in plain words
            log.exception("problem report failed")
            self.tell("Problem report", f"Couldn't save the report. {plain_error(e)}")
            return
        self.tell("Problem report", f"Saved on your Desktop as {out.name}.\n\nSend that file to whoever "
                  "helps you with the app, with a line about what went wrong. It holds the app's "
                  "recent logs and settings, but no passwords, App Secret or Page connections.")
        self.open_folder(out.parent)

    def open_file(self, path) -> None:        # tests replace this
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def open_folder(self, path) -> None:      # tests replace this
        open_folder(path)

    def refresh(self) -> None:
        ok, text = self._invite_state()
        self.invite_button.setEnabled(ok)
        self.invite_note.setText(text)
        n = len(backgrounds())
        self.backgrounds_note.setText(f"{n} photo(s) used behind quote cards." if n else
                                      "Empty: a background is drawn. Put your own photos there to use them.")
        if startup.available():
            self.start_with_windows.blockSignals(True)
            self.start_with_windows.setChecked(paths.Settings.load().start_with_windows and startup.enabled())
            self.start_with_windows.blockSignals(False)

    # saving ---------------------------------------------------------------------------
    def _save(self, **changes) -> None:
        s = replace(paths.Settings.load(), **changes)   # reload: the wizard may have saved meanwhile
        s.save()
        log.info("settings changed: %s", ", ".join(changes))

    def brand(self) -> Brand:
        return Brand.from_settings(replace(paths.Settings.load(), brand_monogram=self.monogram.text().strip(),
                                           brand_name=self.name.text().strip(),
                                           brand_watermark=self.watermark.text().strip()))

    def _brand_changed(self) -> None:
        self._save(brand_monogram=self.monogram.text().strip(), brand_name=self.name.text().strip(),
                   brand_watermark=self.watermark.text().strip())
        self._redraw.start()

    def _start_toggled(self, on: bool) -> None:
        try:
            startup.set_enabled(on)
        except OSError as e:
            self.tell("Start with Windows", f"Windows didn't allow the change. {plain_error(e)}")
            self.refresh()
            return
        self._save(start_with_windows=on)

    # the preview ------------------------------------------------------------------------
    def render_preview(self) -> None:
        self._gen += 1
        gen, brand = self._gen, self.brand()
        self.rendering += 1
        run_in_background(lambda: card_image(brand), lambda img: self._rendered(gen, img),
                          lambda e: self._render_failed(gen, e))

    def _rendered(self, gen: int, img: QImage) -> None:
        if not shiboken6.isValid(self.preview):   # the window closed meanwhile
            return
        self.rendering -= 1
        if gen == self._gen:
            self.preview.setPixmap(QPixmap.fromImage(img))
            self.preview_note.setText("Preview of a quote card in the feed")

    def _render_failed(self, gen: int, e: BaseException) -> None:
        if not shiboken6.isValid(self.preview):
            return
        self.rendering -= 1
        if gen == self._gen:
            self.preview_note.setText(f"Couldn't draw the preview. {plain_error(e)}")
