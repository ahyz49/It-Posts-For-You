import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")   # app windows are tested without a screen
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

from itposts import log


class MemoryKeyring(KeyringBackend):
    """In-memory stand-in for Windows Credential Manager."""

    priority = 1

    def __init__(self):
        super().__init__()
        self.data: dict[tuple[str, str], str] = {}

    def set_password(self, service, username, password):
        self.data[(service, username)] = password

    def get_password(self, service, username):
        return self.data.get((service, username))

    def delete_password(self, service, username):
        if self.data.pop((service, username), None) is None:
            raise PasswordDeleteError("not found")


@pytest.fixture
def memory_keyring():
    return MemoryKeyring()


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Every test gets its own app folder and a clean list of known secrets."""
    monkeypatch.setenv("ITPOSTS_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(log, "_secrets", set())
    return tmp_path / "home"
