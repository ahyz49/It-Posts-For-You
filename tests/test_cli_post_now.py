import pytest
from fakegraph import FakeGraph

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
    photo = tmp_path / "p.jpg"
    photo.write_bytes(b"\xff\xd8x")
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
