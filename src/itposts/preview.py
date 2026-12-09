"""What a post will look like before it is posted, for the Preview window.

Photos, quote cards and Stories go through the same `prepare` the scheduler uses, so the picture
shown is the very file that would be uploaded. Videos are not encoded in full (that can take
minutes): one frame is taken and shaped exactly as the fixed video will be, and the list of
changes is the same plan the fixer follows.
"""

from __future__ import annotations

import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageOps

from itposts.cards import Brand, add_story_text
from itposts.db import COMPATIBLE, Item, ItemKind, PostType
from itposts.media import DEFAULT_LIMITS, Limits, MediaError, video_still
from itposts.prepare import prepare

# The order post types are offered in, per kind of content (the first is the default).
CHOICES: dict[ItemKind, list[PostType]] = {
    ItemKind.IMAGE: [PostType.PHOTO, PostType.STORY],
    ItemKind.VIDEO: [PostType.REEL, PostType.VIDEO, PostType.STORY],
    ItemKind.TEXT: [PostType.TEXT],
    ItemKind.QUOTE: [PostType.PHOTO, PostType.STORY],
}
LABELS = {PostType.PHOTO: "Photo post", PostType.TEXT: "Text post", PostType.VIDEO: "Feed video",
          PostType.REEL: "Reel", PostType.STORY: "Story"}
KIND_NAMES = {ItemKind.IMAGE: "photo", ItemKind.VIDEO: "video", ItemKind.TEXT: "text",
              ItemKind.QUOTE: "quote"}


@dataclass
class Preview:
    post_type: PostType
    picture: Path | None = None           # what is posted (a photo), or a frame of the video
    size: tuple[int, int] | None = None   # of the photo or video as posted
    text: str = ""                        # the post text under the Page name (none on a Story)
    video_title: str = ""                 # a feed video's own title field
    changes: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    seconds: float | None = None          # a video's length as posted


def join(*parts: str) -> str:
    """Joined as the publisher joins them: blank line between the parts that aren't empty."""
    return "\n\n".join(p.strip() for p in parts if p and p.strip())


def choices(kind: ItemKind) -> list[PostType]:
    return [t for t in CHOICES[kind] if kind in COMPATIBLE[t]]


def make_preview(item: Item, post_type: PostType, out_dir: Path, *, brand: Brand | None = None,
                 backgrounds: list[Path] = (), limits: Limits = DEFAULT_LIMITS) -> Preview:
    """Build the preview of `item` posted as `post_type`; files go into out_dir.
    Raises MediaError (with a message for the user) when it can't be posted that way."""
    post_type = PostType(post_type)
    if item.kind not in COMPATIBLE[post_type]:
        raise MediaError(f"A {KIND_NAMES[item.kind]} can't be posted as a {LABELS[post_type]}.")
    title, description = (item.title or "").strip(), (item.description or "").strip()
    if post_type == PostType.TEXT:
        return Preview(post_type, text=join(title, item.text or "", description))
    if item.kind == ItemKind.VIDEO:
        return _video(item, post_type, out_dir, title, description, limits)

    prepared = prepare(post_type, out_dir, file=Path(item.file_path) if item.file_path else None,
                       quote=(item.text or "") if item.kind == ItemKind.QUOTE else "",
                       title=title, description=description, brand=brand,
                       backgrounds=list(backgrounds), limits=limits)
    req = prepared.request
    with Image.open(req.file) as img:
        size = ImageOps.exif_transpose(img).size
        animated = getattr(img, "is_animated", False)
    notes = []
    if animated and post_type == PostType.PHOTO:
        notes.append("An animated GIF moves on Facebook; this shows its first frame.")
    return Preview(post_type, picture=req.file, size=size, changes=prepared.changes, notes=notes,
                   text=_post_text(post_type, req.title, req.description))


def _video(item: Item, post_type: PostType, out_dir: Path, title: str, description: str,
           limits: Limits) -> Preview:
    if not item.file_path:
        raise MediaError(f"A {LABELS[post_type]} needs a video file.")
    still = video_still(Path(item.file_path), post_type, out_dir / f"frame-{post_type}.jpg", limits)
    changes = list(still.plan.changes)
    if post_type == PostType.STORY and (title or description):
        with Image.open(still.path) as img:
            drawn = add_story_text(img, title, description)
        drawn.save(still.path, "JPEG", quality=90)
        changes.append("drew the title and description on the Story")
        title = description = ""
    with Image.open(still.path) as img:
        size = img.size
    at = f"{still.at:.1f}".removesuffix(".0")
    notes = [f"A frame from {at} s into the video. The whole video is fixed when it's posted."]
    p = Preview(post_type, picture=still.path, size=size, changes=changes, notes=notes, seconds=still.seconds)
    if post_type == PostType.VIDEO:
        p.video_title, p.text = title, description     # Facebook's own title and description fields
    else:
        p.text = _post_text(post_type, title, description)
    return p


def _post_text(post_type: PostType, title: str, description: str) -> str:
    """Where the publisher puts title + description (see facebook/publish.py)."""
    if post_type == PostType.STORY:
        return ""                     # drawn on the picture instead; a Story has no post text
    return join(title, description)


def length_text(seconds: float) -> str:
    m, s = divmod(round(seconds), 60)
    return f"{m}:{s:02d}"


def clean_old(root: Path, older_than: float = 3600) -> None:
    """Remove preview folders left behind (for example when the app was closed mid-preview)."""
    if not root.is_dir():
        return
    cutoff = time.time() - older_than
    for d in root.iterdir():
        try:
            if d.is_dir() and d.stat().st_mtime < cutoff:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass
