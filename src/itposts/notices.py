"""THIRD-PARTY-NOTICES.txt: the licences of everything the installed app contains.

Made at build time (``python -m itposts.notices <file>``, see packaging/build.ps1) from the
licence files the bundled packages ship themselves, plus sections for what has no Python
package of its own: Python, Qt (inside PySide6), FFmpeg (inside imageio-ffmpeg) and the HEIC
libraries (inside pi-heif). The installed app shows the file from Settings → About → Licences.
"""

from __future__ import annotations

import importlib.metadata as md
import re
import subprocess
import sys
from pathlib import Path

from itposts import APP_NAME, __version__

LICENSES = Path(__file__).parent / "licenses"
# what pyproject.toml lists under dependencies (the app's own runtime needs)
ROOTS = ["keyring", "pillow", "pi-heif", "imageio-ffmpeg", "PySide6-Essentials"]
LICENSE_FILE = re.compile(r"(LICEN[CS]E|COPYING|NOTICE|AUTHORS)", re.IGNORECASE)
RULE = "=" * 78


def _key(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def bundled() -> list[md.Distribution]:
    """The runtime packages and everything they need on this computer, by name."""
    try:
        from packaging.requirements import Requirement
    except ImportError:                       # pragma: no cover - packaging comes with pip/PyInstaller
        Requirement = None                    # noqa: N806
    found: dict[str, md.Distribution] = {}
    todo = list(ROOTS)
    while todo:
        name = todo.pop()
        if _key(name) in found:
            continue
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            continue
        found[_key(name)] = dist
        for req in dist.requires or []:
            if Requirement is not None:
                r = Requirement(req)
                if r.marker is not None and not r.marker.evaluate({"extra": ""}):
                    continue
                todo.append(r.name)
            elif "extra ==" not in req:
                todo.append(re.split(r"[ ;<>=!~\[(]", req, maxsplit=1)[0])
    return sorted(found.values(), key=lambda d: _key(d.metadata["Name"]))


def _licence_name(dist: md.Distribution) -> str:
    meta = dist.metadata
    if meta.get("License-Expression"):
        return meta["License-Expression"]
    classifiers = [c.split(" :: ")[-1] for c in meta.get_all("Classifier") or []
                   if c.startswith("License ::")]
    short = (meta.get("License") or "").strip()
    if short and "\n" not in short and len(short) < 80:
        return short
    return ", ".join(classifiers) or "see the licence text below"


def _licence_texts(dist: md.Distribution) -> list[tuple[str, str]]:
    texts = []
    for f in dist.files or []:
        if f.suffix == ".py" or not LICENSE_FILE.search(f.name):
            continue
        try:
            data = Path(dist.locate_file(f)).read_text(encoding="utf-8", errors="replace")
            texts.append((f.name, data.strip()))
        except OSError:
            continue
    return texts


def _python_licence() -> str:
    base = Path(sys.base_prefix)
    for p in (base / "LICENSE.txt", base / "lib" / f"python{sys.version_info[0]}.{sys.version_info[1]}"
              / "LICENSE.txt"):
        if p.exists():
            return p.read_text(encoding="utf-8", errors="replace").strip()
    return "Python Software Foundation License Version 2: https://docs.python.org/3/license.html"


def _ffmpeg_build() -> str:
    try:
        from itposts.media import find_ffmpeg

        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        out = subprocess.run([find_ffmpeg(), "-version"], capture_output=True, text=True, timeout=30,
                             creationflags=flags).stdout
        keep = [ln for ln in out.splitlines() if ln.startswith(("ffmpeg version", "configuration:"))]
        return "\n".join(keep)
    except Exception:  # noqa: BLE001 - the notice still names the licence and the source
        return "(ffmpeg build details unavailable)"


def section(title: str, body: str) -> str:
    return f"{RULE}\n{title}\n{RULE}\n\n{body.strip()}\n\n"


def build() -> str:
    parts = [f"{APP_NAME} {__version__}: third-party software\n\n"
             f"{APP_NAME} includes the software below. Each part keeps its own licence, given here.\n"
             "Where a licence (GPL, LGPL) asks for the source code to be available, where to get it\n"
             "is named in that part's section.\n\n"]
    parts.append(section(f"Python {sys.version.split()[0]}", "Licence: Python Software Foundation "
                         "License\nSource: https://www.python.org/downloads/source/\n\n" + _python_licence()))
    parts.append(section(
        "Qt 6 (inside PySide6)",
        "Licence: GNU Lesser General Public License v3 (LGPL-3.0); full text at the end of this file.\n"
        "Qt is used unmodified, as separate libraries (Qt6*.dll in the app folder) that can be replaced.\n"
        "Source: https://download.qt.io/official_releases/qt/ and\n"
        "https://code.qt.io/cgit/pyside/pyside-setup.git/ (PySide6 and Shiboken6)."))
    parts.append(section(
        "FFmpeg (inside imageio-ffmpeg)",
        "Licence: GNU General Public License v3 (GPL-3.0); full text at the end of this file.\n"
        "FFmpeg is a separate program (ffmpeg-*.exe) that the app runs to fix videos; it is used\n"
        "unmodified, as built by the imageio project.\n"
        "Source: https://ffmpeg.org/download.html (FFmpeg) and\n"
        "https://github.com/imageio/imageio-binaries (how this copy was built).\n\n" + _ffmpeg_build()))
    for dist in bundled():
        name, version = dist.metadata["Name"], dist.version
        body = [f"Licence: {_licence_name(dist)}"]
        home = dist.metadata.get("Home-page") or next(
            (u.split(",", 1)[1].strip() for u in dist.metadata.get_all("Project-URL") or []
             if u.lower().startswith(("source", "homepage", "repository"))), "")
        if home:
            body.append(f"Project: {home}")
        for fname, text in _licence_texts(dist):
            body.append(f"\n--- {fname} ---\n{text}")
        parts.append(section(f"{name} {version}", "\n".join(body)))
    for fname in ("LGPL-3.0.txt", "GPL-3.0.txt"):
        parts.append(section(fname.removesuffix(".txt"), (LICENSES / fname).read_text(encoding="utf-8")))
    return "".join(parts)


def write(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build(), encoding="utf-8")
    return path


if __name__ == "__main__":
    print(write(Path(sys.argv[1] if len(sys.argv) > 1 else "THIRD-PARTY-NOTICES.txt")))
