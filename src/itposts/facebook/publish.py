"""Publishing to a Facebook Page (Graph API v27.0).

Endpoints, as documented by Meta (developers.facebook.com, read 2026-12-09):

  photo        POST /{page}/photos            source (multipart), message, published=true
  text         POST /{page}/feed              message
  feed video   POST graph-video…/{page}/videos  upload_phase start → transfer (chunks) → finish
                                              (title, description on finish)
  reel         POST /{page}/video_reels       upload_phase=start → raw upload to the returned
               rupload.facebook.com URL → upload_phase=finish, video_state=PUBLISHED, description
  photo story  POST /{page}/photos published=false → POST /{page}/photo_stories photo_id
  video story  POST /{page}/video_stories     start → rupload → finish

Where the optional title + description go:
  photo       → the post text: title on the first line, description below
  feed video  → Facebook's own title and description fields
  reel        → description (title + description joined, like a caption); title field too
  text        → the text is the post; a title, if given, goes on the first line
  stories     → nothing here: Stories have no text field, so the overlay is drawn onto the image
                beforehand (task 7)

Reels and video Stories are processed by Facebook after "finish"; we poll the video's status so a
rejected video (too short, too low resolution…) is reported as a failure instead of a success.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from itposts.db import PostType
from itposts.facebook.graph import VIDEO_HOST, GraphClient, GraphError
from itposts.log import get_logger
from itposts.platform import PostRequest, PublishError, PublishResult

log = get_logger()

PHOTO_MAX_BYTES = 10 * 1024 * 1024    # Stories doc: "Files can not exceed 10MB"
REELS_PER_24H = 30                    # Reels API: 30 API-published reels per Page per 24 h
CHUNK_FALLBACK = 4 * 1024 * 1024      # used only if Facebook doesn't say how much to send
_DONE = {"complete", "completed"}     # Meta's docs use both spellings


def _join(*parts: str) -> str:
    return "\n\n".join(p.strip() for p in parts if p and p.strip())


class FacebookPublisher:
    def __init__(
        self,
        client: GraphClient | None = None,
        *,
        sleep: Callable[[float], None] = time.sleep,
        poll_every: float = 5.0,
        poll_timeout: float = 600.0,
    ):
        self.client = client or GraphClient()
        self.sleep = sleep
        self.poll_every = poll_every
        self.poll_timeout = poll_timeout

    # ------------------------------------------------------------------ entry point
    def publish(self, page_id: str, token: str, post: PostRequest) -> PublishResult:
        handler = {
            PostType.PHOTO: self._photo,
            PostType.TEXT: self._text,
            PostType.VIDEO: self._feed_video,
            PostType.REEL: self._reel,
            PostType.STORY: self._story,
        }[PostType(post.post_type)]
        if post.post_type != PostType.TEXT:
            _check_file(post)
        try:
            result = handler(page_id, token, post)
        except GraphError as e:
            raise PublishError(e.friendly(), retry=e.is_transient, reconnect=e.is_auth_error) from None
        log.info("published %s on page %s: %s", post.post_type, page_id, result.post_id)
        return result

    # ------------------------------------------------------------------ simple posts
    def _photo(self, page_id: str, token: str, post: PostRequest) -> PublishResult:
        out = self.client.post(
            f"{page_id}/photos", files={"source": post.file},
            message=_join(post.title, post.description) or None, published=True, access_token=token,
        )
        pid = out.get("post_id") or out["id"]
        return PublishResult(pid, f"https://www.facebook.com/{pid}")

    def _text(self, page_id: str, token: str, post: PostRequest) -> PublishResult:
        message = _join(post.title, post.text, post.description)
        if not message:
            raise PublishError("This text post is empty.")
        out = self.client.post(f"{page_id}/feed", message=message, access_token=token)
        return PublishResult(out["id"], f"https://www.facebook.com/{out['id']}")

    # ------------------------------------------------------------------ feed video (chunked)
    def _feed_video(self, page_id: str, token: str, post: PostRequest) -> PublishResult:
        path = post.file
        size = path.stat().st_size
        path_on_page = f"{page_id}/videos"
        start = self.client.post(path_on_page, host=VIDEO_HOST, upload_phase="start",
                                 file_size=size, access_token=token)
        session, video_id = start["upload_session_id"], start["video_id"]
        lo, hi = int(start["start_offset"]), int(start["end_offset"])
        with path.open("rb") as f:
            for _ in range(100_000):  # hard stop; a 10 GB file at 1 MB chunks is 10k rounds
                if lo >= hi:
                    break
                f.seek(lo)
                chunk = f.read(hi - lo if hi > lo else CHUNK_FALLBACK)
                out = self.client.post(
                    path_on_page, host=VIDEO_HOST, files={"video_file_chunk": (path.name, chunk)},
                    upload_phase="transfer", upload_session_id=session, start_offset=lo, access_token=token,
                )
                new_lo, hi = int(out["start_offset"]), int(out["end_offset"])
                if new_lo <= lo:
                    raise PublishError("Facebook stopped accepting the video upload. It will try again.",
                                       retry=True)
                lo = new_lo
        finish = self.client.post(path_on_page, host=VIDEO_HOST, upload_phase="finish",
                                  upload_session_id=session, title=post.title or None,
                                  description=post.description or None, access_token=token)
        if finish.get("success") is False:
            raise PublishError("Facebook didn't accept the finished video upload.", retry=True)
        self._wait_for_video(video_id, token)
        return PublishResult(str(video_id), f"https://www.facebook.com/{page_id}/videos/{video_id}")

    # ------------------------------------------------------------------ reels and stories
    def _rupload(self, edge: str, page_id: str, token: str, path: Path) -> str:
        """start → raw upload of the whole file → returns video_id (not yet published)."""
        start = self.client.post(f"{page_id}/{edge}", upload_phase="start", access_token=token)
        video_id, upload_url = start["video_id"], start["upload_url"]
        data = path.read_bytes()  # Reels ≤ 90 s and Stories ≤ 60 s: small enough for memory
        out = self.client.post_binary(
            upload_url, data,
            {"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(len(data))},
        )
        if not out.get("success"):
            raise PublishError("Facebook didn't accept the video upload. It will try again.", retry=True)
        return str(video_id)

    def _reel(self, page_id: str, token: str, post: PostRequest) -> PublishResult:
        video_id = self._rupload("video_reels", page_id, token, post.file)
        out = self.client.post(
            f"{page_id}/video_reels", upload_phase="finish", video_id=video_id, video_state="PUBLISHED",
            description=_join(post.title, post.description) or None, title=post.title or None,
            access_token=token,
        )
        if not out.get("success", True):
            raise PublishError("Facebook didn't publish the Reel.", retry=True)
        self._wait_for_video(video_id, token)
        return PublishResult(video_id, f"https://www.facebook.com/reel/{video_id}")

    def _story(self, page_id: str, token: str, post: PostRequest) -> PublishResult:
        if is_video(post.file):
            video_id = self._rupload("video_stories", page_id, token, post.file)
            out = self.client.post(f"{page_id}/video_stories", upload_phase="finish", video_id=video_id,
                                   access_token=token)
        else:
            photo = self.client.post(f"{page_id}/photos", files={"source": post.file}, published=False,
                                     access_token=token)
            out = self.client.post(f"{page_id}/photo_stories", photo_id=photo["id"], access_token=token)
        if not out.get("success", True) or "post_id" not in out:
            raise PublishError("Facebook didn't publish the Story.", retry=True)
        pid = str(out["post_id"])
        return PublishResult(pid, f"https://www.facebook.com/{pid}")

    # ------------------------------------------------------------------ processing status
    def _wait_for_video(self, video_id: str, token: str) -> None:
        """Wait until Facebook has processed and published the video, or report why it failed."""
        waited = 0.0
        while True:
            status = self.client.get(str(video_id), fields="status", access_token=token).get("status", {})
            problem = _status_problem(status)
            if problem:
                raise PublishError(f"Facebook rejected the video: {problem}")
            publishing = status.get("publishing_phase", {})
            if (status.get("video_status") == "ready" and publishing.get("status") in _DONE | {None}) or (
                publishing.get("status") in _DONE or publishing.get("publish_status") == "published"
            ):
                return
            if waited >= self.poll_timeout:
                log.warning("video %s still processing after %ss; assuming it will appear", video_id, waited)
                return
            self.sleep(self.poll_every)
            waited += self.poll_every


def _status_problem(status: dict) -> str:
    if status.get("video_status") in ("error", "upload_failed", "expired"):
        for phase in ("uploading_phase", "processing_phase", "publishing_phase"):
            msg = _phase_error(status.get(phase, {}))
            if msg:
                return msg
        return f"video status is '{status['video_status']}'"
    for phase in ("uploading_phase", "processing_phase", "publishing_phase"):
        p = status.get(phase, {})
        msg = _phase_error(p)
        if msg or p.get("status") == "error":
            return msg or f"{phase.split('_')[0]} failed"
    return ""


def _phase_error(phase: dict) -> str:
    err = phase.get("error") or (phase.get("errors") or [None])[0]
    if isinstance(err, dict):
        return err.get("message", "")
    return str(err) if err else ""


VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}
PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tif", ".tiff", ".webp"}


def is_video(path: Path) -> bool:
    return path.suffix.lower() in VIDEO_SUFFIXES


def _check_file(post: PostRequest) -> None:
    path = post.file
    if path is None:
        raise PublishError(f"A {post.post_type} post needs a photo or video file.")
    if not path.is_file():
        raise PublishError(f"The file is missing: {path}. Was it moved or deleted?")
    wants_video = post.post_type in (PostType.VIDEO, PostType.REEL)
    if wants_video and not is_video(path):
        raise PublishError(f"A {post.post_type} needs a video file, not {path.name}.")
    if post.post_type == PostType.PHOTO and is_video(path):
        raise PublishError(f"A photo post needs a picture, not the video {path.name}.")
    if not is_video(path) and path.stat().st_size > PHOTO_MAX_BYTES:
        raise PublishError(f"{path.name} is larger than Facebook's 10 MB limit for photos.")
