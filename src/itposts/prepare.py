"""Turns what the user queued into a ready-to-publish PostRequest.

Steps, in order:
  1. quote text → a quote card (feed 1080x1350 or Story 1080x1920)
  2. the media fixer (task 6): right format, shape, length and size for the post type
  3. Stories: the optional title + description are drawn onto the picture or video, because a
     Story has no post text (feed photos and videos keep them as post text instead)
Everything made here goes into out_dir; the user's own files are never changed.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, replace
from pathlib import Path

from itposts.cards import Brand, add_story_text, quote_seed, render_quote, story_text_layer
from itposts.db import PostType
from itposts.log import get_logger
from itposts.media import DEFAULT_LIMITS, Limits, MediaError, fix, is_video, overlay_video, probe
from itposts.platform import PostRequest

log = get_logger()


@dataclass
class Prepared:
    request: PostRequest
    changes: list[str] = field(default_factory=list)


def prepare(post_type: PostType, out_dir: Path, *, file: Path | None = None, text: str = "", quote: str = "",
            title: str = "", description: str = "", brand: Brand | None = None,
            backgrounds: list[Path] = (), fix_media: bool = True,
            limits: Limits = DEFAULT_LIMITS) -> Prepared:
    post_type = PostType(post_type)
    title, description = title.strip(), description.strip()
    if post_type == PostType.TEXT:
        return Prepared(PostRequest(post_type, text=text, title=title, description=description))
    out_dir.mkdir(parents=True, exist_ok=True)
    changes: list[str] = []

    if quote.strip():
        if post_type not in (PostType.PHOTO, PostType.STORY):
            raise MediaError("A quote card can be posted as a photo or a Story, not as a video.")
        story = post_type == PostType.STORY
        seed = quote_seed(quote)
        if story and (title or description) and brand:
            brand = replace(brand, watermark="")   # the Story text goes where the watermark would be
        img = render_quote(quote, story=story, brand=brand, backgrounds=list(backgrounds), index=seed)
        file = out_dir / f"quote-{seed:08x}-{'story' if story else 'feed'}.jpg"
        img.save(file, "JPEG", quality=92, optimize=True)
        changes.append(f"made a quote card ({img.width}x{img.height})")
    elif file is None:
        raise MediaError(f"A {post_type} post needs a photo or video file.")

    if fix_media:
        fixed = fix(file, post_type, out_dir, limits)
        file, changes = fixed.path, changes + fixed.changes

    if post_type == PostType.STORY and (title or description):
        file = _story_text(file, title, description, out_dir)
        changes.append("drew the title and description on the Story")
        title = description = ""      # drawn on; a Story has nowhere else to show them

    for c in changes:
        log.info("Prepared a %s: %s", post_type, c)
    return Prepared(PostRequest(post_type, file=file, title=title, description=description), changes)


def _story_text(file: Path, title: str, description: str, out_dir: Path) -> Path:
    key = hashlib.sha1(f"{file}|{title}|{description}".encode()).hexdigest()[:8]
    if is_video(file):
        info = probe(file)
        layer = story_text_layer((info.width, info.height), title, description)
        png = out_dir / f"{file.stem}-text-{key}.png"
        layer.save(png)
        try:
            return overlay_video(file, png, out_dir / f"{file.stem}-text-{key}.mp4")
        finally:
            png.unlink(missing_ok=True)
    from PIL import Image, ImageOps

    with Image.open(file) as img:
        out = add_story_text(ImageOps.exif_transpose(img), title, description)
    dest = out_dir / f"{file.stem}-text-{key}.jpg"
    out.save(dest, "JPEG", quality=92, optimize=True)
    return dest
