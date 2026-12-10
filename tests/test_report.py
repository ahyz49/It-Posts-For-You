import logging
import os
import time
import zipfile
from datetime import datetime

import pytest

from itposts import db, invite, log, paths, report
from itposts.vault import Vault

SECRET = "0123456789abcdef0123456789abcdef"
TOKEN = "EAAJpageTokenForTheReportTest1234567890abcdef"
NOW = datetime(2026, 12, 10, 14, 30)


@pytest.fixture
def store():
    s = db.open_db(paths.db_path())
    yield s
    s.close()


def fill(store):
    page = store.add_page("1001", "Daily Motivation")
    q = store.add_queue("Morning photos")
    store.add_item("text", text="Hello", queue_id=q)
    store.add_item("text", text="Again", queue_id=q)
    store.add_event(NOW, "posted", "Posted a photo to Daily Motivation", page_id=page)
    store.record("job-1", page, "photo", "failed", error="Facebook said: try again later")
    return page


def unzip(path):
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n).decode("utf-8") for n in z.namelist()}


def test_report_has_the_summary_and_recent_logs(store):
    fill(store)
    paths.Settings(fb_app_id="1234567890123", brand_name="AH").save()
    logger = log.setup_logging(paths.log_dir())
    logger.info("scheduler started")
    for h in logger.handlers:
        h.flush()
    (paths.log_dir() / "crash.log").write_text("Fatal Python error: boom\n", encoding="utf-8")
    old = paths.log_dir() / "itposts.log.5"
    old.write_text("ancient\n", encoding="utf-8")
    t = time.time() - 30 * 86400
    os.utime(old, (t, t))

    out = report.build(store, paths.app_dir() / "out")
    assert out.name.startswith("IT-Posts-problem-report-") and out.suffix == ".zip"
    files = unzip(out)
    assert set(files) == {"summary.txt", "logs/itposts.log", "logs/crash.log"}   # not the old one
    s = files["summary.txt"]
    for want in ("problem report", "fb_app_id: 1234567890123", "Daily Motivation",
                 "Morning photos: 2 waiting, 0 posted", "Posted a photo", "photo failed",
                 "try again later", "ok    Database: ok", "## Quick checks"):
        assert want in s, want
    assert "scheduler started" in files["logs/itposts.log"]
    assert "boom" in files["logs/crash.log"]
    logging.getLogger(log.LOGGER_NAME).handlers.clear()


def test_no_secret_reaches_the_report(store, memory_keyring, monkeypatch):
    page = fill(store)
    vault = Vault(memory_keyring)
    vault.set_app_secret(SECRET)
    vault.set_page_token("1001", TOKEN)
    monkeypatch.setattr(log, "_secrets", set())         # as if this run never saw them
    code = invite.make("1234567890123", SECRET, "AH")
    monkeypatch.setattr(log, "_secrets", set())
    paths.log_dir().mkdir(parents=True, exist_ok=True)
    (paths.log_dir() / "itposts.log").write_text(
        f"oops {SECRET}\nurl ?access_token={TOKEN}&x=1\nraw {TOKEN}\npasted {code}\n", encoding="utf-8")
    store.add_event(NOW, "problem", f"weird {SECRET}", page_id=page)
    store.record("job-2", page, "photo", "failed", error=f"bad secret {SECRET}")

    out = report.build(store, paths.app_dir(), now=NOW, secrets=report.vault_secrets(vault, store))
    raw = out.read_bytes()
    text = "\n".join(unzip(out).values())
    for secret in (SECRET, TOKEN, code.split(":", 1)[1]):
        assert secret not in text
        assert secret.encode() not in raw
    assert "[hidden]" in text
    assert out.name == "IT-Posts-problem-report-2026-12-10-1430.zip"


def test_vault_that_cant_be_read_still_gives_a_report(store):
    class Broken:
        def get_app_secret(self):
            raise RuntimeError("no Credential Manager")

    assert report.vault_secrets(Broken(), store) == []
    assert report.build(store, paths.app_dir(), now=NOW).exists()


def test_empty_app_still_gives_a_report(store):
    files = unzip(report.build(store, paths.app_dir(), now=NOW))
    assert "## Pages (0)" in files["summary.txt"] and "(none)" in files["summary.txt"]
