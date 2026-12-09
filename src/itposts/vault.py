"""Secret storage: Facebook Page tokens and the user's app secret.

On Windows these live in Windows Credential Manager (Control Panel → Credential Manager →
Windows Credentials, entries starting with "ITPostsForYou"), protected by the user's Windows
login. They never go into the database, settings.json or the log.

Every secret read or written through the vault is also registered with ``itposts.log`` so the
log can blank it out if it ever turns up in an error message.
"""

from __future__ import annotations

import sys

import keyring
from keyring.backend import KeyringBackend
from keyring.errors import KeyringError, PasswordDeleteError

from itposts import log

SERVICE = "ITPostsForYou"
APP_SECRET_KEY = "app-secret"


class VaultUnavailableError(RuntimeError):
    """No secure storage is available on this computer."""


def _page_key(fb_page_id: str) -> str:
    return f"page-token:{fb_page_id}"


def default_backend() -> KeyringBackend:
    if sys.platform == "win32":
        # Chosen explicitly rather than by keyring's plugin discovery, which a packaged
        # (PyInstaller) app can miss.
        from keyring.backends.Windows import WinVaultKeyring

        return WinVaultKeyring()
    return keyring.get_keyring()


class Vault:
    def __init__(self, backend: KeyringBackend | None = None, service: str = SERVICE):
        self.backend = backend or default_backend()
        self.service = service

    # page tokens ------------------------------------------------------------
    def set_page_token(self, fb_page_id: str, token: str) -> None:
        self._set(_page_key(fb_page_id), token)

    def get_page_token(self, fb_page_id: str) -> str | None:
        return self._get(_page_key(fb_page_id))

    def delete_page_token(self, fb_page_id: str) -> None:
        self._delete(_page_key(fb_page_id))

    # app secret --------------------------------------------------------------
    def set_app_secret(self, secret: str) -> None:
        self._set(APP_SECRET_KEY, secret)

    def get_app_secret(self) -> str | None:
        return self._get(APP_SECRET_KEY)

    def delete_app_secret(self) -> None:
        self._delete(APP_SECRET_KEY)

    # internals ---------------------------------------------------------------
    def _set(self, key: str, value: str) -> None:
        value = value.strip()
        if not value:
            raise ValueError("refusing to store an empty secret")
        log.register_secret(value)
        try:
            self.backend.set_password(self.service, key, value)
        except KeyringError as e:
            raise VaultUnavailableError(f"could not save to secure storage: {e}") from None

    def _get(self, key: str) -> str | None:
        try:
            value = self.backend.get_password(self.service, key)
        except KeyringError as e:
            raise VaultUnavailableError(f"could not read secure storage: {e}") from None
        if value:
            log.register_secret(value)
        return value

    def _delete(self, key: str) -> None:
        try:
            self.backend.delete_password(self.service, key)
        except PasswordDeleteError:
            pass  # already gone
        except KeyringError as e:
            raise VaultUnavailableError(f"could not delete from secure storage: {e}") from None
