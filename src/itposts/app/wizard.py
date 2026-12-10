"""The setup wizard: connect Facebook Pages without PowerShell.

Welcome -> Create your Facebook app -> App ID + App Secret -> token from Graph API Explorer ->
pick Pages -> check. A friend with an invite code takes Welcome -> Invite code -> token instead:
the code carries the App ID and App Secret of the owner's app (see ``itposts.invite``).
The Facebook calls run in the background; the App Secret and the tokens go straight to Windows
Credential Manager (through the vault) and never into a file or the log.
"""

from __future__ import annotations

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QLabel,
    QLineEdit,
    QRadioButton,
    QVBoxLayout,
    QWidget,
    QWizard,
    QWizardPage,
)

from itposts import invite
from itposts.app import wizard_text as text
from itposts.app.background import run_in_background
from itposts.app.context import AppContext
from itposts.app.errors import plain_error
from itposts.app.health import PROBLEM, WARNING, check_and_save, load_health
from itposts.db import Store
from itposts.facebook.connect import PageInfo, exchange_token, finish_connect, list_pages
from itposts.log import get_logger, register_secret
from itposts.secret_input import clean, is_app_secret, is_user_token

log = get_logger()

WELCOME, CREATE, DETAILS, TOKEN, PICK, DONE, INVITE = range(7)


def _rich(html: str) -> QLabel:
    lab = QLabel(html)
    lab.setWordWrap(True)
    lab.setTextFormat(Qt.TextFormat.RichText)
    lab.setOpenExternalLinks(True)
    lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
    return lab


def _note(name: str = "wizardNote") -> QLabel:
    lab = QLabel("")
    lab.setObjectName(name)
    lab.setWordWrap(True)
    return lab


class WelcomePage(QWizardPage):
    def __init__(self, has_app: bool):
        super().__init__()
        self.setTitle("Connect your Facebook Pages")
        self.setSubTitle("About 10 minutes, once.")
        box = QVBoxLayout(self)
        box.addWidget(_rich(text.WELCOME))
        self.own_app = QRadioButton("Make my own Facebook app (a few clicks on Facebook's website)")
        self.have_app = QRadioButton("My Facebook app is already made (skip the steps for creating it)")
        self.use_invite = QRadioButton("I have an invite code from a friend (use their Facebook app)")
        self.choice = QButtonGroup(self)
        for b in (self.own_app, self.have_app, self.use_invite):
            self.choice.addButton(b)
            box.addWidget(b)
        (self.have_app if has_app else self.own_app).setChecked(True)
        box.addStretch(1)

    def nextId(self) -> int:  # noqa: N802 - Qt's name
        if self.use_invite.isChecked():
            return INVITE
        return DETAILS if self.have_app.isChecked() else CREATE

    def validatePage(self) -> bool:  # noqa: N802 - Qt's name
        self.wizard().invite = None        # set again by the invite page if that's the way taken
        return True


class InvitePage(QWizardPage):
    """Reads the friend's code and fills in the App ID and secret, then goes on to the token."""

    def __init__(self, wizard: SetupWizard):
        super().__init__()
        self.w = wizard
        self.setTitle("Your invite code")
        self.setSubTitle("The one-line code your friend sent you.")
        box = QVBoxLayout(self)
        box.addWidget(_rich(text.INVITE))
        box.addWidget(QLabel("Invite code"))
        self.code = QLineEdit()
        self.code.setEchoMode(QLineEdit.EchoMode.Password)
        self.code.setPlaceholderText("paste with Ctrl+V; starts with ITPOSTS-INVITE-1:")
        box.addWidget(self.code)
        self.status = _note()
        box.addWidget(self.status)
        box.addStretch(1)
        self.code.textChanged.connect(self._changed)
        self.read: invite.Invite | None = None

    def _changed(self) -> None:
        self.read = None
        value = self.code.text()
        if not value.strip():
            self.status.setText("")
        else:
            try:
                self.read = invite.read(value)
            except invite.InviteError as e:
                self.status.setText("✖ " + str(e))
            else:
                who = escape(self.read.from_name) if self.read.from_name else "your friend"
                self.status.setText(f"✔ Code accepted: you'll post through {who}'s Facebook app.")
        self.completeChanged.emit()

    def isComplete(self) -> bool:  # noqa: N802 - Qt's name
        return self.read is not None

    def validatePage(self) -> bool:  # noqa: N802 - Qt's name
        if self.read is None:
            return False
        details: DetailsPage = self.w.page(DETAILS)
        details.app_id.setText(self.read.app_id)
        details.secret.setText(self.read.secret)
        self.w.invite = self.read
        return True

    def nextId(self) -> int:  # noqa: N802 - Qt's name
        return TOKEN


class CreateAppPage(QWizardPage):
    def __init__(self):
        super().__init__()
        self.setTitle("Step 1: create your Facebook app")
        self.setSubTitle("In your web browser. Click Next when the app is made.")
        box = QVBoxLayout(self)
        box.addWidget(_rich(text.CREATE_APP))
        box.addStretch(1)


class DetailsPage(QWizardPage):
    def __init__(self, wizard: SetupWizard):
        super().__init__()
        self.w = wizard
        self.setTitle("Step 2: your app's ID and secret")
        self.setSubTitle("From your app's settings on developers.facebook.com.")
        box = QVBoxLayout(self)
        box.addWidget(_rich(text.APP_DETAILS))
        box.addWidget(QLabel("App ID"))
        self.app_id = QLineEdit(wizard.settings.fb_app_id)
        self.app_id.setPlaceholderText("a long number, e.g. 1234567890123456")
        box.addWidget(self.app_id)
        box.addWidget(QLabel("App Secret"))
        self.secret = QLineEdit()
        self.secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.secret.setPlaceholderText("paste with Ctrl+V; it stays hidden")
        box.addWidget(self.secret)
        self.hint = _note()
        box.addWidget(self.hint)
        box.addStretch(1)
        self.app_id.textChanged.connect(self._changed)
        self.secret.textChanged.connect(self._changed)
        self._changed()

    def app_id_value(self) -> str:
        return clean(self.app_id.text())

    def secret_value(self) -> str:
        """What was pasted, or the saved secret when the box is left empty for the same app."""
        typed = clean(self.secret.text())
        if typed:
            return typed
        if self.app_id_value() == self.w.settings.fb_app_id and self.w.saved_secret:
            return self.w.saved_secret
        return ""

    def _changed(self) -> None:
        app_id, typed = self.app_id_value(), clean(self.secret.text())
        if app_id and not app_id.isdigit():
            self.hint.setText("The App ID is a number: copy it from App settings → Basic.")
        elif typed and not is_app_secret(typed):
            self.hint.setText("That doesn't look like an App Secret: it is 32 letters and digits. "
                              "Click Show next to it on Facebook, then copy it again.")
        elif typed:
            self.hint.setText(f"✔ App Secret received ({len(typed)} characters).")
        elif self.secret_value():
            self.hint.setText("Your saved App Secret will be used. Paste a new one only if you changed it.")
        else:
            self.hint.setText("")
        self.completeChanged.emit()

    def isComplete(self) -> bool:  # noqa: N802 - Qt's name
        app_id = self.app_id_value()
        return bool(app_id) and app_id.isdigit() and is_app_secret(self.secret_value())


class TokenPage(QWizardPage):
    """Next swaps the token and finds the Pages in the background, then moves on by itself."""

    def __init__(self, wizard: SetupWizard):
        super().__init__()
        self.w = wizard
        self.setTitle("Step 3: let the app post to your Page")
        self.setSubTitle("In Graph API Explorer. Click Next once the token is pasted.")
        box = QVBoxLayout(self)
        self.steps = _rich(text.TOKEN)
        box.addWidget(self.steps)
        box.addWidget(QLabel("Access Token"))
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.token.setPlaceholderText("paste with Ctrl+V; starts with EAA")
        box.addWidget(self.token)
        self.status = _note()
        box.addWidget(self.status)
        box.addStretch(1)
        self.found: list[PageInfo] | None = None
        self.busy = False
        self.token.textChanged.connect(self._changed)

    def initializePage(self) -> None:  # noqa: N802 - Qt's name
        self.found = None
        inv = self.w.invite
        if inv is None:
            self.steps.setText(text.TOKEN)
        else:
            self.steps.setText(text.token_invited(escape(inv.from_name) if inv.from_name else "your friend"))
        self._changed()

    def _changed(self) -> None:
        self.found = None
        value = clean(self.token.text())
        if value and not is_user_token(value):
            self.status.setText("That doesn't look like an access token: it starts with EAA and is long. "
                                "Copy the whole Access Token box again.")
        else:
            self.status.setText("")
        self.completeChanged.emit()

    def isComplete(self) -> bool:  # noqa: N802 - Qt's name
        return not self.busy and is_user_token(clean(self.token.text()))

    def validatePage(self) -> bool:  # noqa: N802 - Qt's name
        if self.found is not None:
            return True
        if self.busy:
            return False
        details: DetailsPage = self.w.page(DETAILS)
        app_id, secret, token = details.app_id_value(), details.secret_value(), clean(self.token.text())
        for s in (secret, token):
            register_secret(s)
        graph = self.w.ctx.make_graph

        def fetch() -> list[PageInfo]:
            client = graph()
            return list_pages(client, exchange_token(client, app_id, secret, token))

        self.busy = True
        self.status.setText("Talking to Facebook…")
        self.completeChanged.emit()
        run_in_background(fetch, self._fetched, self._failed)
        return False

    def _fetched(self, pages: list[PageInfo]) -> None:
        self.busy = False
        self.found = pages
        self.status.setText(f"✔ Found {len(pages)} Page(s).")
        self.completeChanged.emit()
        self.w.next()

    def _failed(self, error: BaseException) -> None:
        self.busy = False
        self.status.setText("✖ " + plain_error(error))
        self.completeChanged.emit()


class PickPage(QWizardPage):
    def __init__(self, wizard: SetupWizard):
        super().__init__()
        self.w = wizard
        self.setTitle("Step 4: choose your Pages")
        self.setSubTitle("Only ticked Pages are connected. You can add more later.")
        self.box = QVBoxLayout(self)
        self.box.addWidget(_rich(text.PICK))
        self.list_area = QWidget()
        self.list_box = QVBoxLayout(self.list_area)
        self.list_box.setContentsMargins(0, 0, 0, 0)
        self.box.addWidget(self.list_area)
        self.status = _note()
        self.box.addWidget(self.status)
        self.box.addStretch(1)
        self.boxes: list[tuple[QCheckBox, PageInfo]] = []

    def initializePage(self) -> None:  # noqa: N802 - Qt's name
        while self.list_box.count():
            old = self.list_box.takeAt(0).widget()
            if old is not None:
                old.hide()
                old.deleteLater()
        self.boxes = []
        known = {p.fb_page_id for p in self.w.store.list_pages()}
        for page in self.w.page(TOKEN).found or []:
            label = page.name + ("   (already connected: will be renewed)" if page.id in known else "")
            cb = QCheckBox(label)
            if page.can_publish:
                cb.setChecked(True)
            else:
                cb.setEnabled(False)
                cb.setText(f"{page.name}   (your role on this Page can't post: "
                           "ask for Content or full control)")
            cb.toggled.connect(self.completeChanged)
            self.list_box.addWidget(cb)
            self.boxes.append((cb, page))
        self.status.setText("")

    def chosen(self) -> list[PageInfo]:
        return [page for cb, page in self.boxes if cb.isChecked()]

    def isComplete(self) -> bool:  # noqa: N802 - Qt's name
        return bool(self.chosen())

    def validatePage(self) -> bool:  # noqa: N802 - Qt's name
        details: DetailsPage = self.w.page(DETAILS)
        try:
            finish_connect(self.w.store, self.w.ctx.vault, details.secret_value(), self.chosen())
        except Exception as e:  # noqa: BLE001 - shown to the user, e.g. no Credential Manager
            log.exception("saving the connection failed")
            self.status.setText("✖ " + plain_error(e))
            return False
        settings = self.w.settings
        if details.app_id_value() != settings.fb_app_id or self.w.invite is not None:
            inv = self.w.invite
            settings.invited_by = (inv.from_name or "a friend") if inv is not None else ""
        settings.fb_app_id = details.app_id_value()
        settings.save()
        self.w.connected = [p.name for p in self.chosen()]
        log.info("setup wizard connected %s", ", ".join(self.w.connected))
        return True


class DonePage(QWizardPage):
    def __init__(self, wizard: SetupWizard):
        super().__init__()
        self.w = wizard
        self.setTitle("Done: checking your Pages")
        self.setSubTitle("Your Pages are connected.")
        box = QVBoxLayout(self)
        self.result = _rich(text.DONE)
        box.addWidget(self.result)
        box.addStretch(1)
        self.checking = False

    def initializePage(self) -> None:  # noqa: N802 - Qt's name
        self.checking = True
        self.result.setText(text.DONE)
        run_in_background(lambda: check_and_save(self.w.ctx), self._checked, self._failed)

    def _checked(self, _count) -> None:
        self.checking = False
        lines = []
        for page in self.w.store.list_pages():
            if page.name not in self.w.connected:
                continue
            name = escape(page.name)
            h = load_health(self.w.store, page.id)
            if h is None:
                lines.append(f"<p><b>{name}</b>: not checked</p>")
            elif h.state == PROBLEM:
                notes = "".join(f"<li>{escape(n)}</li>" for n in h.problems)
                lines.append(f"<p><b>{name}</b>: <span style='color:#c03535'>✖ not working</span>"
                             f"</p><ul>{notes}</ul>")
            else:
                notes = "".join(f"<li>{escape(n)}</li>" for n in h.warnings) if h.state == WARNING else ""
                lines.append(f"<p><b>{name}</b>: <span style='color:#2e7d4f'>✔ working</span>"
                             f"</p>{'<ul>' + notes + '</ul>' if notes else ''}")
        lines.append("<p>Click <b>Finish</b>. Next, add content in the <b>Library</b> and set posting "
                     "times in <b>Schedule</b>.</p>")
        self.result.setText("".join(lines))

    def _failed(self, error: BaseException) -> None:
        self.checking = False
        self.result.setText("<p>Your Pages are connected, but the check didn't finish. "
                            f"{escape(plain_error(error))} The Pages screen can check again later.</p>")


class SetupWizard(QWizard):
    def __init__(self, store: Store, ctx: AppContext | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store
        self.ctx = ctx or AppContext()
        self.settings = self.ctx.load_settings()
        self.connected: list[str] = []
        self.invite: invite.Invite | None = None
        try:
            self.saved_secret = self.ctx.vault.get_app_secret() or ""
        except Exception:  # noqa: BLE001 - no Credential Manager: the user pastes it again
            self.saved_secret = ""
        if self.saved_secret:
            register_secret(self.saved_secret)
        self.setWindowTitle("Connect Facebook Pages")
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.setOption(QWizard.WizardOption.NoBackButtonOnLastPage, True)
        self.setOption(QWizard.WizardOption.NoCancelButtonOnLastPage, True)
        self.setMinimumSize(720, 600)
        self.setPage(WELCOME, WelcomePage(bool(self.settings.fb_app_id)))
        self.setPage(CREATE, CreateAppPage())
        self.setPage(DETAILS, DetailsPage(self))
        self.setPage(TOKEN, TokenPage(self))
        self.setPage(PICK, PickPage(self))
        self.setPage(DONE, DonePage(self))
        self.setPage(INVITE, InvitePage(self))
        self.setStartId(WELCOME)
        self.finished.connect(self._forget_secrets)

    def _forget_secrets(self, _result: int) -> None:
        """Nothing secret stays in the window once it closes."""
        self.page(DETAILS).secret.clear()
        self.page(TOKEN).token.clear()
        self.page(INVITE).code.clear()
        self.saved_secret = ""
        self.invite = None
