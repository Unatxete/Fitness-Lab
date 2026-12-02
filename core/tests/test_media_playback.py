import io
import shutil
import subprocess

import pytest


def _has_libx264() -> bool:
    if shutil.which("ffmpeg") is None:
        return False
    out = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True)
    return "libx264" in out.stdout


needs_ffmpeg = pytest.mark.skipif(not _has_libx264(), reason="ffmpeg with libx264 not installed")


def _h264(seconds=1, fps=30):
    """A tiny but valid raw H.264 elementary stream (what the recorder uploads)."""
    return subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=size=160x90:rate={fps}",
            "-t",
            str(seconds),
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-f",
            "h264",
            "-",
        ],
        capture_output=True,
        check=True,
    ).stdout


def _pts(n, dt_ms, start_ms=0.0, skip=()):
    lines = ["# timecode format v2"]
    t = start_ms
    for i in range(n):
        if i in skip:
            t += dt_ms
        lines.append(f"{t:.3f}")
        t += dt_ms
    return "\n".join(lines) + "\n", t


def _session(client):
    a = client.post("/api/v1/athletes", json={"alias": "pb"}).json()
    client.put("/api/v1/stations/pi5", json={"id": "pi5", "name": "Pi"})
    return client.post(
        "/api/v1/sessions", json={"athlete_id": a["id"], "station_id": "pi5", "module_id": "jumps"}
    ).json()["id"]


def _upload(client, sid, video, pts_text, idx, name="seg.h264", fps="120"):
    r = client.post(
        "/api/v1/media",
        data={
            "session_id": sid,
            "kind": "raw_video",
            "fps_nominal": fps,
            "segment_index": str(idx),
        },
        files={
            "file": (name, io.BytesIO(video)),
            "pts": ("seg.pts", io.BytesIO(pts_text.encode())),
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


@needs_ffmpeg
def test_playback_remuxes_h264_to_a_real_mp4_and_caches_it(client):
    sid = _session(client)
    mid = _upload(client, sid, _h264(), _pts(30, 8.333)[0], 0, fps="30")
    r = client.get(f"/api/v1/media/{mid}/playback")
    assert r.status_code == 200 and r.headers["content-type"] == "video/mp4"
    assert r.content[4:8] == b"ftyp"  # an ISO base media file
    again = client.get(f"/api/v1/media/{mid}/playback")
    assert again.content == r.content
    part = client.get(f"/api/v1/media/{mid}/playback", headers={"Range": "bytes=0-99"})
    assert part.status_code == 206 and len(part.content) == 100  # <video> can seek


@needs_ffmpeg
def test_corrupt_stream_returns_502_and_leaves_no_file(client, tmp_path):
    sid = _session(client)
    mid = _upload(client, sid, b"this is not video" * 50, _pts(5, 8.3)[0], 0)
    assert client.get(f"/api/v1/media/{mid}/playback").status_code == 502
    assert not list((tmp_path / "media").rglob("playback.*"))


def test_unplayable_extension_is_415(client):
    sid = _session(client)
    mid = _upload(client, sid, b"abc", _pts(5, 8.3)[0], 0, name="notes.bin")
    assert client.get(f"/api/v1/media/{mid}/playback").status_code == 415


def test_media_404s(client):
    import uuid

    for path in ("", "/playback", "/pts-report"):
        assert client.get(f"/api/v1/media/{uuid.uuid4()}{path}").status_code == 404


def test_media_endpoints_require_the_api_key(client):
    from fastapi.testclient import TestClient

    sid = _session(client)
    mid = _upload(client, sid, b"abc", _pts(5, 8.3)[0], 0)
    anon = TestClient(client.app)
    for path in (
        f"/media/{mid}",
        f"/media/{mid}/playback",
        f"/media/{mid}/pts-report",
        f"/sessions/{sid}/pts-report",
    ):
        assert anon.get(f"/api/v1{path}").status_code == 401


def test_pts_report_counts_drops_inside_and_between_segments(client):
    sid = _session(client)
    p0, end0 = _pts(120, 1000 / 120, skip={50})  # one frame lost inside segment 0
    p1, _ = _pts(120, 1000 / 120, start_ms=end0 + 2 * (1000 / 120))  # two lost at the boundary
    m0 = _upload(client, sid, b"x", p0, 0)
    _upload(client, sid, b"x", p1, 1)  # uploaded out of order on purpose below
    one = client.get(f"/api/v1/media/{m0}/pts-report").json()
    assert (
        one["missing_frames"] == 1
        and one["frames"] == 120
        and one["real_fps"] == pytest.approx(120, abs=0.5)
    )
    whole = client.get(f"/api/v1/sessions/{sid}/pts-report").json()
    assert whole["segments"] == 2 and whole["frames"] == 240
    assert whole["missing_frames"] == 3  # 1 inside + 2 between segments
    assert whole["dropped_pct"] == pytest.approx(100 * 3 / 243, abs=0.01)
    assert whole["dropped_pct"] > 1.0  # which would FAIL the phase-0 criterion (< 1 %)


def test_pts_report_orders_segments_by_index_not_upload_order(client):
    sid = _session(client)
    p0, end0 = _pts(60, 8.333)
    p1, _ = _pts(60, 8.333, start_ms=end0)
    _upload(client, sid, b"x", p1, 1)
    _upload(client, sid, b"x", p0, 0)
    whole = client.get(f"/api/v1/sessions/{sid}/pts-report").json()
    assert whole["missing_frames"] == 0 and whole["dropped_pct"] == 0.0
