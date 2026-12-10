"""Settings → "Invite a friend": makes the invite code that lets a friend use your Facebook app.

The code holds your App Secret, so the dialog says so plainly, keeps the code hidden until you ask
to see it, and clears the clipboard two minutes after copying if the code is still on it.
"""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from itposts import invite
from itposts.log import get_logger

log = get_logger()

CLEAR_AFTER_MS = 120_000

STEPS = (
    "<b>Before you send it</b><ol>"
    "<li>On <b>developers.facebook.com</b> open your app → <b>App roles</b> → <b>Add people</b> → "
    "<b>Tester</b>, and add your friend's Facebook account. They accept it at "
    "developers.facebook.com → <b>Requests</b>.</li>"
    "<li>Send them the code <b>privately</b> (in person or a direct message), never in a group or "
    "a post.</li>"
    "<li>Once they're connected, delete the message.</li></ol>"
)

WARNING = (
    "This code contains your app's <b>App Secret</b>. Whoever has it can use your Facebook app "
    "(not your Facebook account or your Pages). Only give it to people you trust."
)


class InviteDialog(QDialog):
    def __init__(self, app_id: str, secret: str, from_name: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Invite a friend")
        self.setMinimumWidth(560)
        box = QVBoxLayout(self)
        for html in (WARNING, STEPS):
            lab = QLabel(html)
            lab.setWordWrap(True)
            box.addWidget(lab)

        nrow = QHBoxLayout()
        nrow.addWidget(QLabel("Your name, as your friend will see it:"))
        self.name = QLineEdit(from_name)
        self.name.setMaxLength(60)
        nrow.addWidget(self.name, 1)
        box.addLayout(nrow)

        crow = QHBoxLayout()
        self.code = QLineEdit()
        self.code.setReadOnly(True)
        self.code.setEchoMode(QLineEdit.EchoMode.Password)
        crow.addWidget(self.code, 1)
        self.show_button = QPushButton("Show")
        self.show_button.setCheckable(True)
        self.show_button.toggled.connect(self._show_toggled)
        crow.addWidget(self.show_button)
        self.copy_button = QPushButton("Copy")
        self.copy_button.clicked.connect(self.copy)
        crow.addWidget(self.copy_button)
        box.addLayout(crow)
        self.note = QLabel("")
        self.note.setObjectName("hint")
        box.addWidget(self.note)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)

        self._app_id, self._secret = app_id, secret
        self._clear = QTimer(self)
        self._clear.setSingleShot(True)
        self._clear.setInterval(CLEAR_AFTER_MS)
        self._clear.timeout.connect(self.clear_clipboard)
        self.name.textChanged.connect(self._make)
        self._make()

    def _make(self) -> None:
        self.code.setText(invite.make(self._app_id, self._secret, self.name.text()))

    def _show_toggled(self, on: bool) -> None:
        self.code.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password)
        self.show_button.setText("Hide" if on else "Show")

    def copy(self) -> None:
        QGuiApplication.clipboard().setText(self.code.text())
        self._copied = self.code.text()
        self._clear.start()
        self.note.setText("Copied. Paste it into a private message. The clipboard is cleared in 2 minutes.")
        log.info("invite code copied")

    def clear_clipboard(self) -> None:
        clip = QGuiApplication.clipboard()
        if clip.text() == getattr(self, "_copied", None):
            clip.clear()
            self.note.setText("Clipboard cleared.")

    def done(self, result: int) -> None:  # closing early still clears the clipboard
        if self._clear.isActive():
            self._clear.stop()
            self.clear_clipboard()
        super().done(result)
