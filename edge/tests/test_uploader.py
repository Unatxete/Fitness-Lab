import httpx
import pytest
from agent.drivers.camera import Segment
from agent.uploader import Uploader, UploadError, UploadRejected


@pytest.fixture
def seg(tmp_path):
    v, p = tmp_path / "seg.h264", tmp_path / "seg.pts"
    v.write_bytes(b"video")
    p.write_text("# timecode format v2\n0.000\n8.333\n")
    return Segment(3, v, p, 120.0, 2, {"profile": "jumps"})


def make(handler, retries=3):
    sleeps = []
    up = Uploader(
        "http://api",
        "secret",
        httpx.Client(transport=httpx.MockTransport(handler)),
        retries=retries,
        backoff_s=1.0,
        sleep=sleeps.append,
    )
    return up, sleeps


def test_success_sends_key_fields_and_both_files(seg):
    seen = {}

    def handler(req: httpx.Request):
        seen["key"] = req.headers["x-api-key"]
        seen["body"] = req.read()
        return httpx.Response(201, json={})

    up, _ = make(handler)
    up.upload("sess-1", seg)
    assert seen["key"] == "secret"
    for needle in (b"sess-1", b"raw_video", b"segment_index", b"seg.h264", b"seg.pts", b"video"):
        assert needle in seen["body"]


def test_retries_server_errors_with_exponential_backoff(seg):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(503 if len(calls) < 3 else 201)

    up, sleeps = make(handler)
    up.upload("s", seg)
    assert len(calls) == 3 and sleeps == [1.0, 2.0]


def test_client_errors_are_not_retried(seg):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(413, text="too big")

    up, sleeps = make(handler)
    with pytest.raises(UploadRejected):
        up.upload("s", seg)
    assert len(calls) == 1 and sleeps == []


def test_gives_up_after_retries_and_keeps_the_files(seg):
    def handler(req):
        raise httpx.ConnectError("down")

    up, sleeps = make(handler, retries=2)
    with pytest.raises(UploadError):
        up.upload("s", seg)
    assert len(sleeps) == 2
    assert seg.video_path.exists() and seg.pts_path.exists()  # still there for a later retry
