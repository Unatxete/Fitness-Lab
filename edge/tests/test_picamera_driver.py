"""PiCamera against a fake picamera2, and SegmentWriter on synthetic frames.

Nothing here proves the driver works on a real Pi 5 (CLAUDE.md §15 still has to record that);
it checks the logic we own: cutting on keyframes, pts that match the written frames, the
sensor mode and encoder arguments, and that every failure reaches on_error.
"""

import sys
import types
from pathlib import Path

import pytest
from agent.drivers.camera import PiCamera, SegmentWriter

DT_NS = 8_333_334  # 120 fps, rounded up so 120 frames last at least 1 s
BASE_NS = 5_000_000_123_456  # monotonic SensorTimestamp, deliberately not a multiple of 1000


def read_pts_ms(path: Path) -> list[float]:
    lines = path.read_text().splitlines()
    assert lines[0] == "# timecode format v2"
    return [float(x) for x in lines[1:]]


# ---------------------------------------------------------------- SegmentWriter


def make_writer(tmp_path, segment_s=1.0, ext="h264"):
    out: list = []
    w = SegmentWriter(tmp_path, ext, segment_s, 120, lambda: {"k": 1}, out.append)
    return w, out


def test_cuts_only_on_a_keyframe_after_the_deadline(tmp_path):
    w, out = make_writer(tmp_path, segment_s=1.0)
    t = 0
    for i in range(300):  # 2.5 s at 120 fps, a keyframe every 0.5 s
        w.write(b"x", i % 60 == 0, t)
        t += DT_NS
    w.close()
    assert [s.frames for s in out] == [120, 120, 60]
    for s in out:
        pts = read_pts_ms(s.pts_path)
        assert len(pts) == s.frames == s.video_path.stat().st_size  # 1 byte per frame
        assert s.settings == {"k": 1}


def test_no_cut_without_a_keyframe_and_no_frames_lost(tmp_path):
    w, out = make_writer(tmp_path, segment_s=1.0)
    for i in range(400):  # only frame 0 is a keyframe: the deadline passes but nothing may cut
        w.write(b"x", i == 0, i * DT_NS)
    assert out == []
    w.close()
    assert [s.frames for s in out] == [400]


def test_leading_frames_before_the_first_keyframe_are_dropped(tmp_path):
    w, out = make_writer(tmp_path)
    for i in range(10):
        w.write(b"x", i == 4, i * DT_NS)
    w.close()
    assert [s.frames for s in out] == [6]
    assert read_pts_ms(out[0].pts_path)[0] == pytest.approx(4 * DT_NS / 1e6, abs=0.001)


def test_pts_gaps_are_preserved_and_close_is_idempotent(tmp_path):
    w, out = make_writer(tmp_path)
    for i, t in enumerate([0, DT_NS, 3 * DT_NS, 4 * DT_NS]):  # one frame lost before the third
        w.write(b"x", i == 0, t)
    w.close()
    w.close()
    assert len(out) == 1
    pts = read_pts_ms(out[0].pts_path)
    assert pts[2] - pts[1] == pytest.approx(2 * DT_NS / 1e6, abs=0.001)


def test_nothing_written_emits_nothing(tmp_path):
    w, out = make_writer(tmp_path)
    w.close()
    assert out == []
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------- PiCamera + fake picamera2


class _Output:
    def __init__(self, pts=None):
        self.recording = False

    def start(self):
        self.recording = True

    def stop(self):
        self.recording = False


class _Encoder:
    def __init__(self, **kw):
        self.kw = kw
        self.output = None


def install_fake_picamera2(
    monkeypatch, *, fail_init=False, relative_ts=False, frames=300, key_every=60, strict_libav=False
):
    """A picamera2 that 'captures' `frames` frames synchronously when start() is called."""
    cams: list = []

    class Picamera2:
        def __init__(self):
            if fail_init:
                raise RuntimeError("no camera attached")
            self.post_callback = None
            self.encoder = None
            self.closed = False
            self.config_kw = None
            cams.append(self)

        def create_video_configuration(self, **kw):
            self.config_kw = kw
            return kw

        def configure(self, cfg):
            pass

        def start_encoder(self, enc):
            self.encoder = enc
            enc.output.start()

        def start(self):
            for i in range(frames):
                ts_ns = BASE_NS + i * DT_NS
                req = types.SimpleNamespace(get_metadata=lambda ts=ts_ns: {"SensorTimestamp": ts})
                self.post_callback(req)
                enc_ts_us = (i * DT_NS if relative_ts else ts_ns) // 1000
                self.encoder.output.outputframe(b"f", i % key_every == 0, enc_ts_us)

        def stop_encoder(self):
            self.encoder.output.stop()

        def stop(self):
            pass

        def close(self):
            self.closed = True

    class LibavH264Encoder(_Encoder):
        if strict_libav:  # an older picamera2 without the framerate argument

            def __init__(self, bitrate=None, repeat=True, iperiod=30):
                super().__init__(bitrate=bitrate, repeat=repeat, iperiod=iperiod)

    pkg = types.ModuleType("picamera2")
    pkg.Picamera2 = Picamera2
    enc = types.ModuleType("picamera2.encoders")
    enc.LibavH264Encoder = LibavH264Encoder
    enc.MJPEGEncoder = _Encoder
    outs = types.ModuleType("picamera2.outputs")
    outs.Output = _Output
    for name, mod in (("picamera2", pkg), ("picamera2.encoders", enc), ("picamera2.outputs", outs)):
        monkeypatch.setitem(sys.modules, name, mod)
    return cams


def run_driver(profile, tmp_path):
    segs, errors = [], []
    cam = PiCamera()
    cam.start(profile, tmp_path / "out", segs.append, errors.append)
    cam.stop()
    return segs, errors


@pytest.mark.parametrize("relative_ts", [False, True])
def test_records_segments_with_pts_that_match_the_frames(
    monkeypatch, profile, tmp_path, relative_ts
):
    cams = install_fake_picamera2(monkeypatch, relative_ts=relative_ts)
    segs, errors = run_driver(profile, tmp_path)
    assert errors == []
    assert [s.frames for s in segs] == [120, 120, 60]
    expected = [(BASE_NS + i * DT_NS) / 1e6 for i in range(300)]
    got = [p for s in segs for p in read_pts_ms(s.pts_path)]
    assert len(got) == 300
    # absolute pts even when the encoder reports times relative to its first frame
    assert max(abs(a - b) for a, b in zip(got, expected, strict=True)) < 0.002
    cam = cams[0]
    assert cam.closed
    assert cam.config_kw["sensor"] == {"output_size": (1536, 864), "bit_depth": 10}
    assert cam.config_kw["main"]["size"] == (1280, 720)
    assert cam.encoder.kw == {
        "bitrate": 12_000_000,
        "repeat": True,
        "iperiod": 120,
        "framerate": 120,
    }
    assert cam.encoder.preset == "ultrafast"  # from the profile


def test_older_libav_without_framerate_argument_still_works(monkeypatch, profile, tmp_path):
    cams = install_fake_picamera2(monkeypatch, strict_libav=True)
    segs, errors = run_driver(profile, tmp_path)
    assert errors == [] and sum(s.frames for s in segs) == 300
    assert "framerate" not in cams[0].encoder.kw


def test_no_camera_reports_the_error_instead_of_dying_silently(monkeypatch, profile, tmp_path):
    install_fake_picamera2(monkeypatch, fail_init=True)
    segs, errors = run_driver(profile, tmp_path)
    assert segs == []
    assert len(errors) == 1 and "no camera attached" in errors[0]


def test_missing_picamera2_is_reported(monkeypatch, profile, tmp_path):
    monkeypatch.setitem(sys.modules, "picamera2", None)  # makes `import picamera2` fail
    segs, errors = run_driver(profile, tmp_path)
    assert segs == [] and "picamera2 not available" in errors[0]


def test_write_failure_reaches_on_error_and_stops_writing(monkeypatch, profile, tmp_path):
    install_fake_picamera2(monkeypatch)

    def boom(*a, **k):
        raise OSError("No space left on device")

    monkeypatch.setattr(SegmentWriter, "write", boom)
    segs, errors = run_driver(profile, tmp_path)
    assert segs == [] and len(errors) == 1 and "No space left" in errors[0]


def test_a_stalled_camera_is_reported_instead_of_recording_an_empty_clip(
    monkeypatch, profile, tmp_path
):
    import time

    from agent.drivers import camera as camera_mod

    install_fake_picamera2(monkeypatch, frames=0)  # the pipeline never delivers a frame
    monkeypatch.setattr(camera_mod, "STALL_S", 0.05)
    segs, errors = [], []
    cam = PiCamera()
    cam.start(profile, tmp_path / "out", segs.append, errors.append)
    deadline = time.monotonic() + 5
    while not errors and time.monotonic() < deadline:
        time.sleep(0.05)
    cam.stop()
    assert segs == [] and len(errors) == 1 and "camera stalled" in errors[0]
