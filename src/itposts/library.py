"""The app's own copy of every photo and video in the queues (media/library/).

Files are copied in when added, so moving or deleting the original can't break a scheduled post.
The same file added twice is stored once (its name carries part of a hash of its contents).
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from itposts import paths
from itposts.db import ItemKind, Store
from itposts.media import VIDEO_SUFFIXES, is_video

PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif"}
MEDIA_SUFFIXES = PHOTO_SUFFIXES | VIDEO_SUFFIXES


class LibraryError(ValueError):
    """A file can't be added; the message is meant for the user."""


def library_dir() -> Path:
    return paths.media_dir() / "library"


def is_media(path: Path) -> bool:
    return path.suffix.lower() in MEDIA_SUFFIXES


def kind_of(path: Path) -> ItemKind:
    return ItemKind.VIDEO if is_video(path) else ItemKind.IMAGE


def copy_in(src: Path) -> Path:
    src = Path(src).expanduser().resolve()
    if not src.is_file():
        raise LibraryError(f"The file is missing: {src}")
    if not is_media(src):
        raise LibraryError(f"{src.name} isn't a photo or video this app knows.")
    h = hashlib.sha1()
    with open(src, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    lib = library_dir()
    lib.mkdir(parents=True, exist_ok=True)
    dest = lib / f"{src.stem[:40]}-{h.hexdigest()[:10]}{src.suffix.lower()}"
    if not dest.exists():
        tmp = dest.with_suffix(dest.suffix + ".part")
        shutil.copy2(src, tmp)
        tmp.replace(dest)            # a half-copied file never looks finished
    return dest


def forget_file(store: Store, file_path: str | None) -> bool:
    """Delete a library file once no item uses it any more. Files outside the library are never
    touched. Returns True if a file was deleted."""
    if not file_path:
        return False
    path = Path(file_path)
    try:
        inside = path.resolve().is_relative_to(library_dir().resolve())
    except OSError:
        return False
    if not inside or store.file_in_use(file_path):
        return False
    try:
        path.unlink(missing_ok=True)
    except OSError:
        return False
    return True
