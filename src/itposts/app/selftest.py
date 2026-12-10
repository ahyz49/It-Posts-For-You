"""``ITPostsForYou.exe --self-test``: proves that a built (frozen) app has everything it needs.

Used by the build and installer checks on GitHub's Windows machines, and handy on a friend's PC.
It touches none of your data: it works in a temporary folder, makes no Facebook calls and only
*reads* Credential Manager (an entry that doesn't exist). The report goes to ``--report <file>``
(the app has no console window) and the exit code is 0 when every check passed.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from collections.abc import Callable
from pathlib import Path

from itposts import APP_NAME, __version__


def _checks(work: Path) -> list[tuple[str, Callable[[], str]]]:
    def database() -> str:
        from itposts.db import ItemKind, open_db

        store = open_db(work / "selftest.db")
        try:
            qid = store.add_queue("Self-test")
            store.add_item(ItemKind.TEXT, text="hello", queue_id=qid)
            return f"{len(store.list_items(qid))} item saved and read back"
        finally:
            store.close()

    def window() -> str:
        from PySide6.QtWidgets import QApplication

        from itposts.app.window import MainWindow
        from itposts.db import open_db

        app = QApplication.instance() or QApplication(["selftest"])
        store = open_db(work / "window.db")
        try:
            w = MainWindow(store, settings_file=work / "window.ini")
            for name in w.screens:
                w.go(name)
                app.processEvents()
            w.close()
            w.deleteLater()
            app.processEvents()
            return f"{len(w.screens)} screens opened"
        finally:
            store.close()

    def photos() -> str:
        from PIL import Image

        from itposts.db import PostType
        from itposts.media import fix

        src = work / "photo.png"
        Image.new("RGB", (1600, 900), (30, 120, 200)).save(src)
        fixed = fix(src, PostType.STORY, work / "out")
        import pi_heif  # noqa: F401 - iPhone photos (HEIC) need it

        return f"photo fixed to {Image.open(fixed.path).size}, HEIC support loaded"

    def videos() -> str:
        from itposts.db import PostType
        from itposts.media import find_ffmpeg, fix, probe

        ffmpeg = find_ffmpeg()
        src = work / "clip.mp4"
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25",
                        "-f", "lavfi", "-i", "sine=frequency=440", "-t", "1", "-shortest",
                        "-pix_fmt", "yuv420p", "-y", str(src)],
                       check=True, capture_output=True, timeout=120, creationflags=flags)
        fixed = fix(src, PostType.REEL, work / "out")
        info = probe(fixed.path)
        return f"video fixed to a {info.width}×{info.height} Reel with ffmpeg"

    def quote_card() -> str:
        from itposts.cards import Brand, render_quote

        img = render_quote("Small steps every day.", brand=Brand("AH", "Self test"))
        return f"quote card {img.size[0]}×{img.size[1]}"

    def credential_manager() -> str:
        from itposts.vault import Vault

        if sys.platform != "win32":
            return "skipped (Windows only)"

        found = Vault().get_page_token("selftest-does-not-exist")
        return "reachable" if found is None else "reachable (unexpected entry)"

    def secure_connection() -> str:
        import ssl

        ctx = ssl.create_default_context()
        return f"{len(ctx.get_ca_certs()) or 'system'} certificates available"

    return [("Database", database), ("Window", window), ("Photos", photos), ("Videos", videos),
            ("Quote cards", quote_card), ("Credential Manager", credential_manager),
            ("Secure connections", secure_connection)]


def run(report: Path | None = None) -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    work = Path(tempfile.mkdtemp(prefix="itposts-selftest-"))
    home = os.environ.get("ITPOSTS_HOME")
    os.environ["ITPOSTS_HOME"] = str(work / "home")     # never the real data folder
    kind = "built app" if getattr(sys, "frozen", False) else "Python"
    lines = [f"{APP_NAME} {__version__} self-test ({kind})"]
    failed = 0
    try:
        for name, check in _checks(work):
            start = time.monotonic()
            try:
                result = check()
            except Exception:  # noqa: BLE001 - reported, then the next check runs
                failed += 1
                lines.append(f"FAIL  {name}\n" + "".join("      " + ln for ln in
                                                         traceback.format_exc().splitlines(True)))
            else:
                lines.append(f"ok    {name}: {result} ({time.monotonic() - start:.1f} s)")
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if home is None:
            os.environ.pop("ITPOSTS_HOME", None)
        else:
            os.environ["ITPOSTS_HOME"] = home
    lines.append("All checks passed." if not failed else f"{failed} check(s) failed.")
    text = "\n".join(lines) + "\n"
    if report is not None:
        report.write_text(text, encoding="utf-8")
    if sys.stdout is not None:
        try:
            sys.stdout.write(text)
        except (OSError, ValueError):
            pass
    return 1 if failed else 0
