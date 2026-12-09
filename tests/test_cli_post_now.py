import pytest
from fakegraph import FakeGraph
from media_factory import photo as make_photo
from PIL import Image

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


def test_post_now_quote_card(setup, capsys):
    fake, _ = setup
    fake.on("POST", "1001/photos", {"id": "5", "post_id": "1001_10"})
    assert cli.main(["post-now", "--page", "1001", "--type", "photo", "--quote", "Keep going.",
                     "--title", "Monday"]) == 0
    assert "made a quote card (1080x1350)" in capsys.readouterr().out
    (call,) = [c for c in fake.calls if c["path"].endswith("1001/photos")]
    assert call["form"]["message"] == "Monday"
    assert call["files"]["source"][1][:2] == b"\xff\xd8"


def test_fix_story_with_text(tmp_path, capsys):
    src = make_photo(tmp_path / "pic.jpg", size=(1080, 1920))
    assert cli.main(["fix", "--type", "story", "--file", str(src), "--title", "Hello"]) == 0
    assert "drew the title and description on the Story" in capsys.readouterr().out
    assert (tmp_path / "pic-story-fixed.jpg").is_file()


def test_quote_and_brand_commands(tmp_path, capsys):
    assert cli.main(["brand", "--monogram", "abcd", "--watermark", "Follow us"]) == 0
    out = capsys.readouterr().out
    assert "Monogram:  abc" in out and "Watermark: Follow us" in out
    assert paths.Settings.load().brand_watermark == "Follow us"
    assert cli.main(["quote", "--text", "Keep going.", "--out", str(tmp_path)]) == 0
    with Image.open(tmp_path / "quote-story.jpg") as img:
        assert img.size == (1080, 1920)
    with Image.open(tmp_path / "quote-feed.jpg") as img:
        assert img.size == (1080, 1350)


def test_post_now_writes_the_activity_log(setup, capsys):
    fake, _ = setup
    fake.on("POST", "1001/feed", {"id": "1001_3"}, (400, "error_token_expired.json"))
    assert cli.main(["post-now", "--page", "1001", "--type", "text", "--text", "hi"]) == 0
    assert cli.main(["post-now", "--page", "1001", "--type", "text", "--text", "hi"]) == 1
    capsys.readouterr()
    assert cli.main(["log"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert "Posted" in lines[0] and "Posted the text to Ahmad Test Page (post now)." in lines[0]
    assert " ! Reconnect a Page" in lines[1]
    assert cli.main(["log", "--attention"]) == 0
    assert len(capsys.readouterr().out.strip().splitlines()) == 1


def test_log_when_empty(capsys):
    assert cli.main(["log"]) == 0
    assert "Nothing yet." in capsys.readouterr().out
