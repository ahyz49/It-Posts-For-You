import logging
import sys
import uuid

import pytest
from keyring.errors import KeyringError

from itposts import db, log, paths
from itposts.vault import Vault, VaultUnavailableError

TOKEN = "EAAGm0PX4ZCpsBAFakeTokenValue1234567890abcdefXYZ"
SECRET = "f00dfacecafe1234567890abcdef0000"


# ----------------------------------------------------------------- app folder and settings
def test_app_folder_layout(isolated_home):
    assert paths.app_dir() == isolated_home
    for p in (paths.media_dir(), paths.log_dir()):
        assert p.is_dir() and p.parent == isolated_home
    assert paths.db_path().parent == isolated_home


def test_windows_default_location(monkeypatch, tmp_path):
    monkeypatch.delenv("ITPOSTS_HOME")
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert paths.app_dir() == tmp_path / "Local" / "ITPostsForYou"


def test_settings_roundtrip_and_defaults():
    s = paths.Settings.load()
    assert s == paths.Settings()
    s.fb_app_id, s.dry_run = "123456", True
    s.save()
    assert paths.Settings.load() == s


def test_settings_survive_damage_and_unknown_keys():
    p = paths.settings_path()
    p.write_text("{not json", encoding="utf-8")
    assert paths.Settings.load() == paths.Settings()
    p.write_text('﻿{"dry_run": true, "from_a_newer_version": 1}', encoding="utf-8")
    assert paths.Settings.load().dry_run is True


# ----------------------------------------------------------------- vault
def test_vault_page_tokens(memory_keyring):
    v = Vault(memory_keyring)
    assert v.get_page_token("1001") is None
    v.set_page_token("1001", f"  {TOKEN}\n")  # pasted with stray whitespace
    assert v.get_page_token("1001") == TOKEN
    v.delete_page_token("1001")
    v.delete_page_token("1001")  # deleting twice is fine
    assert v.get_page_token("1001") is None


def test_vault_app_secret(memory_keyring):
    v = Vault(memory_keyring)
    v.set_app_secret(SECRET)
    assert v.get_app_secret() == SECRET
    assert ("ITPostsForYou", "app-secret") in memory_keyring.data
    v.delete_app_secret()
    assert v.get_app_secret() is None


def test_vault_refuses_empty(memory_keyring):
    with pytest.raises(ValueError):
        Vault(memory_keyring).set_page_token("1", "   ")


def test_vault_reports_broken_storage(memory_keyring, monkeypatch):
    def boom(*_):
        raise KeyringError("locked")

    monkeypatch.setattr(memory_keyring, "get_password", boom)
    with pytest.raises(VaultUnavailableError, match="secure storage"):
        Vault(memory_keyring).get_page_token("1")


# ----------------------------------------------------------------- secrets never leak
def test_token_never_written_to_database_or_settings(memory_keyring):
    store = db.open_db(paths.db_path())
    page_id = store.add_page("1001", "My Page")
    Vault(memory_keyring).set_page_token("1001", TOKEN)
    store.record("manual:1", page_id, "photo", "posted", fb_post_id="1001_1")
    store.close()
    s = paths.Settings(fb_app_id="123")
    s.save()
    for f in paths.app_dir().rglob("*"):
        if f.is_file():
            data = f.read_bytes()
            assert TOKEN.encode() not in data, f
            assert TOKEN.encode("utf-16-le") not in data, f


def test_log_hides_registered_and_token_like_secrets(memory_keyring):
    logger = log.setup_logging(paths.log_dir())
    v = Vault(memory_keyring)
    v.set_app_secret(SECRET)
    other = "EAAB" + "x" * 40  # never registered, but shaped like a Facebook token
    logger.error("upload failed for %s with secret %s", TOKEN, SECRET)
    logger.error("GET https://graph.facebook.com/v1/me?access_token=abc123secret&fields=id")
    logger.error("server said: %s", other)
    try:
        raise RuntimeError(f"bad token {TOKEN}")
    except RuntimeError:
        logger.exception("crash")
    for h in logger.handlers:
        h.flush()
    text = (paths.log_dir() / "itposts.log").read_text(encoding="utf-8")
    for leaked in (TOKEN, SECRET, "abc123secret", other):
        assert leaked not in text
    assert text.count(log.MASK) >= 5
    assert "fields=id" in text  # the rest of the message survives
    for h in logger.handlers:
        h.close()


def test_redact_leaves_ordinary_text_alone():
    log.register_secret("abc")  # too short to register
    assert log.redact("abc posted at 09:00 on page 1001") == "abc posted at 09:00 on page 1001"


@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows Credential Manager")
def test_real_windows_credential_manager():
    v = Vault(service=f"ITPostsForYou-test-{uuid.uuid4().hex[:8]}")
    try:
        v.set_page_token("1001", TOKEN)
        assert v.get_page_token("1001") == TOKEN
    finally:
        v.delete_page_token("1001")
    assert v.get_page_token("1001") is None


def test_logging_setup_is_repeatable():
    a = log.setup_logging(paths.log_dir())
    b = log.setup_logging(paths.log_dir())
    assert a is b and len(b.handlers) == 1
    assert b.level == logging.INFO
    for h in b.handlers:
        h.close()
