import argparse
from datetime import datetime, timedelta

import pytest
from media_factory import photo
from test_scheduler import FakeFacebook

from itposts import cli, cli_plan, db, paths
from itposts.runlock import AlreadyRunning, RunLock
from itposts.vault import Vault

TOKEN = "EAAJpageTokenOne000000000000000000000000AA"


@pytest.fixture
def page(monkeypatch, memory_keyring):
    monkeypatch.setattr(cli, "Vault", lambda: Vault(memory_keyring))
    store = db.open_db(paths.db_path())
    store.add_page("1001", "Ahmad Test Page")
    store.close()
    Vault(memory_keyring).set_page_token("1001", TOKEN)


def out(capsys):
    return capsys.readouterr().out


def test_queues_and_adding_content(page, tmp_path, capsys):
    folder = tmp_path / "pics"
    folder.mkdir()
    photo(folder / "b.jpg")
    photo(folder / "a.png", fmt="PNG")
    (folder / "notes.txt").write_text("ignored")
    assert cli.main(["queue", "add", "Motivation"]) == 0
    assert cli.main(["add", "--queue", "motivation", "--folder", str(folder), "--quote", "Keep going.",
                     "--title", "Daily"]) == 0
    assert "Added 3 to 'motivation'. Now waiting: 2 image, 1 quote." in out(capsys)
    assert cli.main(["queue", "show", "Motivation"]) == 0
    shown = out(capsys)
    assert shown.index("a-") < shown.index("b-") < shown.index("Keep going.")     # by name, then the quote
    assert "[title: Daily]" in shown
    lib = list((paths.media_dir() / "library").iterdir())
    assert len(lib) == 2                                                   # copied into the app


def test_adding_creates_a_missing_queue_and_reports_mistakes(page, tmp_path, capsys):
    assert cli.main(["add", "--queue", "New", "--text", "hello"]) == 0
    assert "Made a new queue 'New'." in out(capsys)
    assert cli.main(["add", "--queue", "New", "--file", str(tmp_path / "gone.jpg")]) == 1
    assert "The file is missing" in capsys.readouterr().err
    assert cli.main(["queue", "show", "Nope"]) == 1
    assert "There's no queue called 'Nope'. Queues: New." in capsys.readouterr().err


def test_slots(page, capsys):
    cli.main(["add", "--queue", "Motivation", "--quote", "One", "--quote", "Two"])
    assert cli.main(["slot", "add", "--days", "mon,wed", "--time", "9am", "--type", "photo",
                     "--queue", "Motivation", "--page", "Ahmad Test Page", "--name", "Morning"]) == 1
    assert "time must be HH:MM" in capsys.readouterr().err
    assert cli.main(["slot", "add", "--days", "every", "--time", "09:00", "--type", "photo",
                     "--queue", "Motivation", "--page", "Ahmad Test Page", "--name", "Morning"]) == 0
    assert "has 2 item(s) a photo can use" in out(capsys)
    assert cli.main(["slot", "list"]) == 0
    assert "#1  every day 09:00  photo from 'Motivation' to Ahmad Test Page  Morning" in out(capsys)
    assert cli.main(["slot", "add", "--days", "mon", "--time", "10:00", "--type", "reel",
                     "--queue", "Motivation", "--page", "Nobody"]) == 1
    assert "No connected Page called 'Nobody'" in capsys.readouterr().err
    assert cli.main(["slot", "remove", "1"]) == 0 and cli.main(["slot", "list"]) == 0
    assert "No weekly times yet" in out(capsys)


def test_schedule_and_dry_run(page, capsys):
    soon = (datetime.now() + timedelta(days=1)).replace(hour=15, minute=30, second=0, microsecond=0)
    assert cli.main(["schedule", "--at", f"{soon:%Y-%m-%d %H:%M}", "--type", "text",
                     "--page", "Ahmad Test Page", "--text", "Big news tomorrow"]) == 0
    assert "Planned one-off post #1" in out(capsys)
    assert cli.main(["schedule", "--at", "2020-01-01 10:00", "--type", "text", "--page", "Ahmad Test Page",
                     "--text", "x"]) == 1
    assert "has already passed" in capsys.readouterr().err
    assert cli.main(["schedule", "--at", f"{soon:%Y-%m-%d %H:%M}", "--type", "reel", "--page",
                     "Ahmad Test Page", "--text", "x"]) == 1
    assert "can't be posted as reel" in capsys.readouterr().err
    store = db.open_db(paths.db_path())
    assert store.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 1   # the bad one was removed
    store.close()
    assert cli.main(["dry-run", "--days", "3"]) == 0
    text = out(capsys)
    line = f'{soon:%a %d %b} 15:30   text  to Ahmad Test Page: text: "Big news tomorrow"   [one-off]'
    assert line in text


def test_dry_run_with_nothing_planned(page, capsys):
    assert cli.main(["dry-run"]) == 0
    assert "Nothing planned." in out(capsys)


def test_run_once_posts_what_is_due(page, monkeypatch, capsys):
    fb = FakeFacebook()
    monkeypatch.setattr(cli_plan, "FacebookPublisher", lambda *_: fb)
    cli.main(["add", "--queue", "Q", "--text", "hello world"])
    now = datetime.now()
    store = db.open_db(paths.db_path())
    store.set_state("last_tick", (now - timedelta(minutes=1)).isoformat(timespec="seconds"))
    item = store.add_item("text", text="right now")
    store.conn.execute(
        "INSERT INTO fixed_posts (item_id, post_type, run_at, created_at) VALUES (?, 'text', ?, '')",
        (item, (now - timedelta(seconds=30)).isoformat(timespec="minutes")))
    store.conn.execute("INSERT INTO fixed_post_pages VALUES (1, 1)")
    store.close()
    out(capsys)
    assert cli.main(["run", "--once", "--no-notify"]) == 0
    assert "Posted: Posted the text to Ahmad Test Page." in out(capsys)
    assert [p.text for _, p in fb.posts] == ["right now"]
    assert cli.main(["run", "--once", "--no-notify"]) == 0      # nothing new: never twice
    assert len(fb.posts) == 1
    assert cli.main(["log"]) == 0
    assert "Posted the text to Ahmad Test Page." in out(capsys)


def test_run_loop_keeps_going_until_stopped(page, monkeypatch, memory_keyring, capsys):
    monkeypatch.setattr(cli_plan, "FacebookPublisher", lambda *_: FakeFacebook())
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 3:
            raise KeyboardInterrupt

    store = db.open_db(paths.db_path())
    args = argparse.Namespace(once=False, every=30, no_notify=True)
    with pytest.raises(KeyboardInterrupt):
        cli_plan.cmd_run(store, Vault(memory_keyring), args, sleep=sleep)
    assert sleeps == [30, 30, 30]
    assert "is running" in out(capsys)
    with RunLock(paths.app_dir() / "run.lock"):     # the lock was released
        pass
    store.close()


def test_only_one_copy_can_run(page, capsys):
    with RunLock(paths.app_dir() / "run.lock"):
        with pytest.raises(AlreadyRunning):
            RunLock(paths.app_dir() / "run.lock").__enter__()
        assert cli.main(["run", "--once", "--no-notify"]) == 1
    assert "already running" in capsys.readouterr().err


def test_notification_text_is_escaped():
    from itposts.events import Event, EventKind
    from itposts.notify import toast_env

    env = toast_env(Event(EventKind.FAILED, 'Page <A> & "B" failed' + "x" * 300, datetime.now()))
    assert env["ITPOSTS_TOAST_TITLE"] == "IT Posts For You: A post failed"
    assert env["ITPOSTS_TOAST_BODY"].startswith("Page &lt;A&gt; &amp; &quot;B&quot; failed")
    assert len(env["ITPOSTS_TOAST_BODY"]) < 260


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="needs Windows PowerShell")
def test_notification_script_is_valid_powershell():
    import os
    import subprocess

    from itposts.notify import SCRIPT

    check = ("$errs = $null; [void][System.Management.Automation.Language.Parser]::ParseInput("
             "$env:ITPOSTS_SCRIPT, [ref]$null, [ref]$errs); $errs.Count")
    done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", check],
                          capture_output=True, text=True, env={**os.environ, "ITPOSTS_SCRIPT": SCRIPT},
                          timeout=60)
    assert done.stdout.strip() == "0", done.stdout + done.stderr
