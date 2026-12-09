import pytest
from test_facebook_connect import APP_ID, APP_SECRET, PAGE1_TOKEN, SHORT, happy_graph

from itposts import cli, paths
from itposts.facebook.graph import GraphClient
from itposts.vault import Vault


@pytest.fixture
def wired(monkeypatch, memory_keyring):
    fake = happy_graph()
    monkeypatch.setattr(cli, "GraphClient", lambda: GraphClient(fake))
    monkeypatch.setattr(cli, "Vault", lambda: Vault(memory_keyring))
    return fake, memory_keyring


def test_connect_pages_check(wired, monkeypatch, capsys):
    answers = iter([APP_ID, "1"])  # App ID, then pick page 1
    secrets = iter([APP_SECRET, SHORT])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    monkeypatch.setattr(cli, "getpass", lambda _: next(secrets))
    assert cli.main(["connect"]) == 0
    out = capsys.readouterr().out
    assert "Connected: Daily Motivation" in out and PAGE1_TOKEN not in out
    assert paths.Settings.load().fb_app_id == APP_ID

    assert cli.main(["pages"]) == 0
    assert "Daily Motivation  (id 1001)" in capsys.readouterr().out

    assert cli.main(["check"]) == 0
    assert "OK       Daily Motivation" in capsys.readouterr().out


def test_connect_bad_choice_is_reported(wired, monkeypatch, capsys):
    answers = iter([APP_ID, "7"])
    secrets = iter([APP_SECRET, SHORT])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    monkeypatch.setattr(cli, "getpass", lambda _: next(secrets))
    assert cli.main(["connect"]) == 1
    assert "'7' is not one of the numbers" in capsys.readouterr().err


def test_check_with_nothing_connected(wired, capsys):
    assert cli.main(["check"]) == 1
    assert "No Pages connected" in capsys.readouterr().out


def test_pages_empty(capsys):
    assert cli.main(["pages"]) == 0
    assert "itposts connect" in capsys.readouterr().out


def test_connect_when_ctrl_v_does_not_paste(wired, monkeypatch, capsys):
    """Classic console: hidden prompts get ^V; the tool reads the clipboard instead."""
    from itposts import secret_input

    answers = iter([APP_ID, ""])
    clipboard = iter([APP_SECRET, SHORT])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    monkeypatch.setattr(cli, "getpass", lambda _: "\x16")
    monkeypatch.setattr(secret_input, "read_clipboard", lambda: next(clipboard))
    assert cli.main(["connect"]) == 0
    out = capsys.readouterr().out
    assert "App Secret received (32 characters)" in out
    assert "Connected: Daily Motivation, Cooking Tips" in out
    assert APP_SECRET not in out and SHORT not in out
