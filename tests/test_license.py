"""The free edition has every feature; unknown feature names are a programming mistake."""

import pytest

from itposts import license
from itposts.license import FEATURES, License


def test_free_edition_has_everything():
    assert license.current().edition == "Free"
    assert all(license.enabled(f.key) for f in FEATURES)
    assert license.current().description == "Free edition: everything included"


def test_a_switched_off_feature_and_an_unknown_one():
    lic = License("Paid", off=frozenset({"post.video"}))
    assert not lic.enabled("post.video") and lic.enabled("post.story")
    with pytest.raises(KeyError):
        lic.enabled("no.such.feature")


def test_settings_shows_the_edition(tmp_path, qtbot):
    from itposts.app.settings_screen import SettingsScreen
    from itposts.db import open_db

    store = open_db(tmp_path / "x.db")
    try:
        s = SettingsScreen(store)
        qtbot.addWidget(s)
        assert "Free edition: everything included" in s.version_label.text()
    finally:
        store.close()
