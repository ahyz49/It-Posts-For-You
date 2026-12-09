import pytest
from fakegraph import FakeGraph
from media_factory import photo as make_photo

from itposts import cli, db, paths
from itposts.facebook.graph import GraphClient
from itposts.vault import Vault

TOKEN = "EAAJpageTokenOne000000000000000000000000AA"


@pytest.fixture
def setup(monkeypatch, memory_keyring, tmp_path):
    fake = FakeGraph()
    monkeypatch.setattr(cli, "GraphClient", lambda: GraphClient(fake))
    monkeypatch.setattr(cli, "Vault", lambda: Vault(memory_keyring))
    store = db.open_db(paths.db_path())
    store.add_page("1001", "Ahmad Test Page")
    store.close()
    Vault(memory_keyring).set_page_token("1001", TOKEN)
    photo = make_photo(tmp_path / "p.jpg")
    return fake, photo


def history():
    store = db.open_db(paths.db_path())
    rows = [dict(r) for r in store.recent_history()]
    store.close()
    return rows


def test_post_now_photo_by_page_name(setup, capsys):
    fake, photo = setup
    fake.on("POST", "1001/photos", {"id": "5", "post_id": "1001_7"})
    assert cli.main(["post-now", "--page", "ahmad test page", "--type", "photo", "--file", str(photo),
                     "--title", "Hello"]) == 0
    out = capsys.readouterr().out
    assert "Published. Post id 1001_7" in out and "facebook.com/1001_7" in out
    (row,) = history()
    assert (row["status"], row["fb_post_id"], row["post_type"]) == ("posted", "1001_7", "photo")
    assert row["job_key"].startswith("manual:")


def test_post_now_failure_is_recorded(setup, capsys):
    fake, _ = setup
    fake.on("POST", "1001/feed", (400, "error_token_expired.json"))
    assert cli.main(["post-now", "--page", "1001", "--type", "text", "--text", "hi"]) == 1
    assert "Reconnect" in capsys.readouterr().err
    (row,) = history()
    assert row["status"] == "failed" and "Reconnect" in row["error"]


def test_post_now_unknown_page(setup, capsys):
    assert cli.main(["post-now", "--page", "Nope", "--type", "text", "--text", "hi"]) == 1
    assert "Connected Pages: Ahmad Test Page" in capsys.readouterr().err


def test_post_now_fixes_the_file_first(setup, tmp_path, capsys):
    fake, _ = setup
    fake.on("POST", "1001/photos", {"id": "5", "post_id": "1001_8"})
    webp = make_photo(tmp_path / "pic.webp", fmt="WEBP")
    assert cli.main(["post-now", "--page", "1001", "--type", "photo", "--file", str(webp)]) == 0
    out = capsys.readouterr().out
    assert "Fixed pic.webp for Facebook:\n  - converted WEBP to JPEG" in out
    (call,) = [c for c in fake.calls if c["path"].endswith("1001/photos")]
    name, data = call["files"]["source"]
    assert name.endswith(".jpg") and data[:2] == b"\xff\xd8"


def test_post_now_no_fix_sends_the_file_as_is(setup, tmp_path, capsys):
    fake, _ = setup
    fake.on("POST", "1001/photos", {"id": "5", "post_id": "1001_9"})
    webp = make_photo(tmp_path / "pic.webp", fmt="WEBP")
    assert cli.main(["post-now", "--page", "1001", "--type", "photo", "--file", str(webp), "--no-fix"]) == 0
    assert "Fixed" not in capsys.readouterr().out


def test_post_now_unfixable_file_is_recorded(setup, tmp_path, capsys):
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"nope")
    assert cli.main(["post-now", "--page", "1001", "--type", "photo", "--file", str(bad)]) == 1
    assert "isn't a picture" in capsys.readouterr().err
    (row,) = history()
    assert row["status"] == "failed"


def test_fix_command_saves_next_to_the_original(tmp_path, capsys):
    src = make_photo(tmp_path / "wide.jpg", size=(400, 300))
    assert cli.main(["fix", "--type", "story", "--file", str(src)]) == 0
    out = capsys.readouterr().out
    dest = tmp_path / "wide-story-fixed.jpg"
    assert dest.is_file() and f"Saved as {dest}" in out and "blurred 9:16 background" in out
    assert cli.main(["fix", "--type", "story", "--file", str(dest)]) == 0
    assert "Nothing to fix" in capsys.readouterr().out
