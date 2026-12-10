"""THIRD-PARTY-NOTICES.txt names every bundled part, its licence and where its source is."""

from itposts import notices
from itposts.app.settings_screen import SettingsScreen, notices_file
from itposts.db import open_db


def test_every_bundled_part_is_named_with_its_licence():
    text = notices.build()
    for dist in notices.bundled():
        assert f"{dist.metadata['Name']} {dist.version}" in text
    for must in ("Python 3.", "Qt 6 (inside PySide6)", "FFmpeg (inside imageio-ffmpeg)",
                 "https://ffmpeg.org/download.html", "https://download.qt.io/",
                 "GNU LESSER GENERAL PUBLIC LICENSE", "GNU GENERAL PUBLIC LICENSE", "libheif", "libde265"):
        assert must in text, must
    names = {notices._key(d.metadata["Name"]) for d in notices.bundled()}
    assert {"keyring", "pillow", "pi-heif", "imageio-ffmpeg", "pyside6-essentials", "shiboken6"} <= names
    assert "pillow-heif" not in names                 # GPL wheels: not bundled


def test_licences_button_opens_the_file(tmp_path, qtbot, isolated_home):
    store = open_db(tmp_path / "x.db")
    try:
        s = SettingsScreen(store)
        qtbot.addWidget(s)
        opened = []
        s.open_file = opened.append
        s.licences_button.click()
        assert opened == [isolated_home / "THIRD-PARTY-NOTICES.txt"] and opened[0].stat().st_size > 50_000
        assert notices_file() == opened[0]
    finally:
        store.close()
