"""What the built app and the installer rely on: --self-test, --quit, --forget-secrets."""

import subprocess
import sys

from PySide6.QtCore import QCoreApplication

from itposts import paths
from itposts.app import main as app_main
from itposts.app.single import SingleInstance, ask_running_copy_to_quit, is_running, server_name
from itposts.db import open_db
from itposts.vault import Vault


def test_self_test_passes_and_writes_a_report(tmp_path, isolated_home):
    report = tmp_path / "report.txt"
    assert app_main.main(["ITPostsForYou.exe", "--self-test", "--report", str(report)]) == 0
    text = report.read_text(encoding="utf-8")
    assert "All checks passed." in text and "FAIL" not in text
    assert "Videos: video fixed" in text and "Window: 7 screens" in text
    assert not isolated_home.exists() or not (isolated_home / "itposts.db").exists()   # no real data


def test_self_test_reports_a_failure(tmp_path, monkeypatch):
    from itposts.app import selftest

    real = selftest._checks
    monkeypatch.setattr(selftest, "_checks", lambda work: real(work)[:1] + [("Broken", lambda: 1 / 0)])
    report = tmp_path / "r.txt"
    assert selftest.run(report) == 1
    assert "FAIL  Broken" in report.read_text(encoding="utf-8") and "1 check(s) failed." in \
        report.read_text(encoding="utf-8")


def test_quit_asks_the_running_copy_and_waits(qtbot):
    name = server_name("quit-test")
    single = SingleInstance(name)
    asked = []

    def stop():
        asked.append(1)
        single.server.close()

    single.quit_requested.connect(stop)
    assert is_running(name)
    proc = subprocess.Popen([sys.executable, "-c", (
        "import sys; from PySide6.QtCore import QCoreApplication; app = QCoreApplication([]);"
        "from itposts.app.single import ask_running_copy_to_quit;"
        f"sys.exit(0 if ask_running_copy_to_quit({name!r}, wait_s=20) else 1)")])
    qtbot.waitUntil(lambda: bool(asked), timeout=15_000)
    assert proc.wait(timeout=30) == 0
    assert not is_running(name)


def test_quit_with_nothing_running():
    QCoreApplication.instance() or QCoreApplication([])
    assert ask_running_copy_to_quit(server_name("nobody-here"), wait_s=1)


def test_forget_secrets(memory_keyring, monkeypatch):
    vault = Vault(memory_keyring)
    monkeypatch.setattr(app_main, "Vault", lambda: vault)
    store = open_db(paths.db_path())
    store.add_page("111", "P")
    store.close()
    vault.set_app_secret("0123456789abcdef0123456789abcdef")
    vault.set_page_token("111", "EAAB" + "x" * 40)
    assert app_main.forget_secrets() == 0
    assert vault.get_app_secret() is None and vault.get_page_token("111") is None
    assert memory_keyring.data == {}


def test_start_with_windows_option(monkeypatch):
    from itposts import startup

    calls = []
    monkeypatch.setattr(startup, "set_enabled", calls.append)
    assert app_main.main(["x", "--start-with-windows", "off"]) == 0
    assert paths.Settings.load().start_with_windows is False and calls == [False]
    assert app_main.main(["x", "--start-with-windows", "on"]) == 0
    assert paths.Settings.load().start_with_windows is True and calls == [False, True]
