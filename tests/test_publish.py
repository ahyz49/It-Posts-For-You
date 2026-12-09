"""Publisher tests. Replies follow the examples in Meta's v27.0 docs (Posts, Video API publishing,
Reels Publishing API, Facebook Stories API), read 2026-12-09."""

import pytest
from fakegraph import FakeGraph

from itposts.db import PostType
from itposts.facebook.graph import GraphClient
from itposts.facebook.publish import PHOTO_MAX_BYTES, FacebookPublisher
from itposts.platform import PostRequest, PublishError

PAGE = "1001"
TOKEN = "EAAJpageTokenOne000000000000000000000000AA"
RUPLOAD = "rupload.facebook.com/video-upload/v27.0/"


@pytest.fixture
def media(tmp_path):
    files = {
        "photo": tmp_path / "sunset.jpg",
        "video": tmp_path / "clip.mp4",
        "big": tmp_path / "huge.png",
    }
    files["photo"].write_bytes(b"\xff\xd8jpeg" * 10)
    files["video"].write_bytes(bytes(range(256)) * 40)  # 10,240 bytes
    with files["big"].open("wb") as f:
        f.truncate(PHOTO_MAX_BYTES + 1)
    return files


def publisher(fake, **kw):
    sleeps = []
    pub = FacebookPublisher(GraphClient(fake), sleep=sleeps.append, poll_every=5, **kw)
    pub.sleeps = sleeps
    return pub


READY = {"status": {"video_status": "ready", "uploading_phase": {"status": "complete"},
                    "processing_phase": {"status": "complete"},
                    "publishing_phase": {"status": "complete", "publish_status": "published"}}}
PROCESSING = {"status": {"video_status": "processing", "uploading_phase": {"status": "complete"},
                         "processing_phase": {"status": "in_progress"},
                         "publishing_phase": {"status": "not_started"}}}
TOO_LOW = {"status": {"video_status": "processing", "uploading_phase": {"status": "complete"},
                      "processing_phase": {"status": "not_started", "error": {
                          "message": "Resolution too low. Video must have a minimum resolution of 540p."}},
                      "publishing_phase": {"status": "not_started"}}}


# ----------------------------------------------------------------- photo and text
def test_photo_with_title_and_description(media):
    fake = FakeGraph().on("POST", f"{PAGE}/photos", {"id": "555", "post_id": f"{PAGE}_777"})
    res = publisher(fake).publish(PAGE, TOKEN, PostRequest(
        PostType.PHOTO, file=media["photo"], title="Sunday Sunset", description="Taken at the beach."))
    assert res.post_id == f"{PAGE}_777" and res.url.endswith(f"{PAGE}_777")
    call = fake.calls[0]
    assert call["form"] == {"message": "Sunday Sunset\n\nTaken at the beach.", "published": "true",
                            "access_token": TOKEN}
    assert call["files"]["source"] == ("sunset.jpg", media["photo"].read_bytes())


def test_photo_without_text_sends_no_message(media):
    fake = FakeGraph().on("POST", f"{PAGE}/photos", {"id": "555", "post_id": f"{PAGE}_777"})
    publisher(fake).publish(PAGE, TOKEN, PostRequest(PostType.PHOTO, file=media["photo"]))
    assert "message" not in fake.calls[0]["form"]


def test_text_post():
    fake = FakeGraph().on("POST", f"{PAGE}/feed", {"id": f"{PAGE}_888"})
    res = publisher(fake).publish(PAGE, TOKEN, PostRequest(PostType.TEXT, text="Keep going. "))
    assert res.post_id == f"{PAGE}_888"
    assert fake.calls[0]["form"] == {"message": "Keep going.", "access_token": TOKEN}


def test_empty_text_post_is_refused():
    with pytest.raises(PublishError, match="empty"):
        publisher(FakeGraph()).publish(PAGE, TOKEN, PostRequest(PostType.TEXT, text="  "))


# ----------------------------------------------------------------- feed video (chunked)
def test_feed_video_chunked_upload(media):
    size = media["video"].stat().st_size  # 10,240
    fake = (
        FakeGraph()
        .on("POST", f"{PAGE}/videos",
            {"upload_session_id": "S1", "video_id": "V1", "start_offset": "0", "end_offset": "4096"},
            {"start_offset": "4096", "end_offset": "8192"},
            {"start_offset": "8192", "end_offset": str(size)},
            {"start_offset": str(size), "end_offset": str(size)},
            {"success": True})
        .on("GET", "V1", PROCESSING, READY)
    )
    pub = publisher(fake)
    res = pub.publish(PAGE, TOKEN, PostRequest(
        PostType.VIDEO, file=media["video"], title="How we bake", description="Full recipe below."))
    assert res.post_id == "V1"
    posts = [c for c in fake.calls if c["method"] == "POST"]
    assert all(c["host"] == "graph-video.facebook.com" for c in posts)
    assert posts[0]["form"] == {"upload_phase": "start", "file_size": str(size), "access_token": TOKEN}
    chunks = [c for c in posts if c["form"].get("upload_phase") == "transfer"]
    assert [c["form"]["start_offset"] for c in chunks] == ["0", "4096", "8192"]
    assert b"".join(c["files"]["video_file_chunk"][1] for c in chunks) == media["video"].read_bytes()
    assert posts[-1]["form"] == {"upload_phase": "finish", "upload_session_id": "S1",
                                 "title": "How we bake", "description": "Full recipe below.",
                                 "access_token": TOKEN}
    assert pub.sleeps == [5]  # polled once while processing


def test_feed_video_stuck_upload_is_reported(media):
    fake = FakeGraph().on(
        "POST", f"{PAGE}/videos",
        {"upload_session_id": "S1", "video_id": "V1", "start_offset": "0", "end_offset": "4096"},
        {"start_offset": "0", "end_offset": "4096"})  # Facebook makes no progress
    with pytest.raises(PublishError) as exc:
        publisher(fake).publish(PAGE, TOKEN, PostRequest(PostType.VIDEO, file=media["video"]))
    assert exc.value.retry


# ----------------------------------------------------------------- reels
def reel_graph(status=READY):
    return (
        FakeGraph()
        .on("POST", f"{PAGE}/video_reels",
            {"video_id": "R1", "upload_url": f"https://{RUPLOAD}R1"}, {"success": True})
        .on("POST", f"{RUPLOAD}R1", {"success": True})
        .on("GET", "R1", status)
    )


def test_reel_flow(media):
    fake = reel_graph()
    res = publisher(fake).publish(PAGE, TOKEN, PostRequest(
        PostType.REEL, file=media["video"], title="Morning", description="#motivation"))
    assert res.post_id == "R1" and "/reel/R1" in res.url
    start, upload, finish = fake.calls[0], fake.calls[1], fake.calls[2]
    assert start["form"] == {"upload_phase": "start", "access_token": TOKEN}
    assert upload["host"] == "rupload.facebook.com"
    assert upload["headers"]["Authorization"] == f"OAuth {TOKEN}"
    assert upload["headers"]["offset"] == "0"
    assert upload["headers"]["file_size"] == str(media["video"].stat().st_size)
    assert upload["body"] == media["video"].read_bytes()
    assert upload["params"] == {}  # token not in the URL
    assert finish["form"] == {"upload_phase": "finish", "video_id": "R1", "video_state": "PUBLISHED",
                              "description": "Morning\n\n#motivation", "title": "Morning",
                              "access_token": TOKEN}


def test_reel_rejected_during_processing(media):
    with pytest.raises(PublishError, match="minimum resolution of 540p") as exc:
        publisher(reel_graph(TOO_LOW)).publish(PAGE, TOKEN, PostRequest(PostType.REEL, file=media["video"]))
    assert not exc.value.retry  # the same file would fail again


def test_reel_processing_timeout_is_not_a_failure(media):
    pub = publisher(reel_graph(PROCESSING), poll_timeout=20)
    assert pub.publish(PAGE, TOKEN, PostRequest(PostType.REEL, file=media["video"])).post_id == "R1"
    assert sum(pub.sleeps) == 20


def test_failed_raw_upload(media):
    fake = reel_graph()
    fake.routes[("POST", f"{RUPLOAD}R1")] = [{"success": False}]
    with pytest.raises(PublishError, match="upload") as exc:
        publisher(fake).publish(PAGE, TOKEN, PostRequest(PostType.REEL, file=media["video"]))
    assert exc.value.retry


# ----------------------------------------------------------------- stories
def test_photo_story(media):
    fake = (FakeGraph()
            .on("POST", f"{PAGE}/photos", {"id": "P9"})
            .on("POST", f"{PAGE}/photo_stories", {"success": True, "post_id": 1234}))
    res = publisher(fake).publish(PAGE, TOKEN, PostRequest(
        PostType.STORY, file=media["photo"], title="drawn on the image, not sent"))
    assert res.post_id == "1234"
    upload, story = fake.calls
    assert upload["form"] == {"published": "false", "access_token": TOKEN}  # no message for stories
    assert story["form"] == {"photo_id": "P9", "access_token": TOKEN}


def test_video_story(media):
    fake = (FakeGraph()
            .on("POST", f"{PAGE}/video_stories",
                {"video_id": "VS1", "upload_url": f"https://{RUPLOAD}VS1"},
                {"success": True, "post_id": 4321})
            .on("POST", f"{RUPLOAD}VS1", {"success": True}))
    res = publisher(fake).publish(PAGE, TOKEN, PostRequest(PostType.STORY, file=media["video"]))
    assert res.post_id == "4321"
    assert fake.calls[-1]["form"] == {"upload_phase": "finish", "video_id": "VS1", "access_token": TOKEN}


def test_story_without_post_id_is_a_failure(media):
    fake = (FakeGraph().on("POST", f"{PAGE}/photos", {"id": "P9"})
            .on("POST", f"{PAGE}/photo_stories", {"success": False}))
    with pytest.raises(PublishError, match="Story"):
        publisher(fake).publish(PAGE, TOKEN, PostRequest(PostType.STORY, file=media["photo"]))


# ----------------------------------------------------------------- checks and errors
@pytest.mark.parametrize(("ptype", "key", "match"), [
    (PostType.PHOTO, None, "needs a photo or video"),
    (PostType.REEL, "photo", "needs a video file"),
    (PostType.VIDEO, "photo", "needs a video file"),
    (PostType.PHOTO, "video", "needs a picture"),
    (PostType.PHOTO, "big", "10 MB"),
    (PostType.STORY, "big", "10 MB"),
])
def test_file_checks_before_any_request(media, ptype, key, match):
    fake = FakeGraph()
    with pytest.raises(PublishError, match=match):
        publisher(fake).publish(PAGE, TOKEN, PostRequest(ptype, file=media[key] if key else None))
    assert fake.calls == []


def test_missing_file(tmp_path):
    with pytest.raises(PublishError, match="missing"):
        publisher(FakeGraph()).publish(PAGE, TOKEN, PostRequest(PostType.PHOTO, file=tmp_path / "gone.jpg"))


def test_expired_token_asks_to_reconnect(media):
    fake = FakeGraph().on("POST", f"{PAGE}/photos", (400, "error_token_expired.json"))
    with pytest.raises(PublishError) as exc:
        publisher(fake).publish(PAGE, TOKEN, PostRequest(PostType.PHOTO, file=media["photo"]))
    assert exc.value.reconnect and not exc.value.retry
    assert "Reconnect" in exc.value.message


def test_rate_limit_is_retried_later(media):
    fake = FakeGraph().on("POST", f"{PAGE}/feed", (400, "error_rate_limit.json"))
    with pytest.raises(PublishError) as exc:
        publisher(fake).publish(PAGE, TOKEN, PostRequest(PostType.TEXT, text="hi"))
    assert exc.value.retry and not exc.value.reconnect
