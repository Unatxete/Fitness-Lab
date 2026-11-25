"""Camera drivers (CLAUDE.md §11).

`SimulatedCamera` lets the whole pipeline run on a development machine.
`PiCamera` drives the IMX708 through picamera2 and is UNVERIFIED until the
hardware checks of section 15 are recorded: do not assume it works on a Pi yet.

Both emit one `Segment` every `segment_s` seconds. The pts file uses the same
"timecode format v2" as `rpicam-vid --save-pts` (milliseconds, one frame per line).
"""

from __future__ import annotations

import logging
import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from fitlab_sdk.timing import clock_offset_ns

from agent.profiles import Profile

log = logging.getLogger(__name__)


@dataclass
class Segment:
    index: int
    video_path: Path
    pts_path: Path
    fps_nominal: float
    frames: int
    settings: dict[str, Any] = field(default_factory=dict)

    def size_bytes(self) -> int:
        return sum(p.stat().st_size for p in (self.video_path, self.pts_path) if p.exists())

    def delete(self) -> None:
        for p in (self.video_path, self.pts_path):
            p.unlink(missing_ok=True)


OnSegment = Callable[[Segment], None]
OnError = Callable[[str], None]


class CameraDriver(Protocol):
    def start(
        self, profile: Profile, out_dir: Path, on_segment: OnSegment, on_error: OnError
    ) -> None: ...

    def stop(self) -> None:
        """Stop capturing and flush the final (possibly short) segment."""


def write_pts_file(path: Path, pts_ns: list[int]) -> None:
    lines = ["# timecode format v2"] + [f"{t / 1e6:.3f}" for t in pts_ns]
    path.write_text("\n".join(lines) + "\n")


def camera_settings(profile: Profile) -> dict[str, Any]:
    c = profile.camera
    return {
        "profile": profile.profile,
        "width": c.width,
        "height": c.height,
        "fps": c.fps,
        "encoder": c.encoder,
        "lens_position": c.lens_position,
        "shutter_us": c.shutter_us,
        "analogue_gain": c.analogue_gain,
        "calibration_key": c.calibration_key,
        # SensorTimestamp is CLOCK_MONOTONIC: store the offset to UTC at each clip start (§11)
        "clock_offset_ns": clock_offset_ns(),
    }


class SimulatedCamera:
    """Fake camera: random bytes and realistic pts (optionally with dropped frames)."""

    def __init__(self, speed: float = 1.0, drop_every: int = 0, bytes_per_frame: int = 64) -> None:
        self.speed, self.drop_every, self.bpf = speed, drop_every, bytes_per_frame
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(
        self, profile: Profile, out_dir: Path, on_segment: OnSegment, on_error: OnError
    ) -> None:
        self._stop.clear()
        out_dir.mkdir(parents=True, exist_ok=True)
        self._thread = threading.Thread(
            target=self._run, args=(profile, out_dir, on_segment), daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)

    def _segment(
        self, profile: Profile, out_dir: Path, idx: int, n: int, t0: int, gidx: int
    ) -> tuple[Segment, int, int]:
        dt = int(1e9 / profile.camera.fps)
        pts: list[int] = []
        t = t0
        for _ in range(n):
            gidx += 1
            if self.drop_every and gidx % self.drop_every == 0:
                t += dt  # a frame was lost: the gap shows up in the pts
            pts.append(t)
            t += dt
        video = out_dir / f"seg_{idx:05d}.h264"
        video.write_bytes(random.randbytes(max(1, n * self.bpf)))
        ptsf = out_dir / f"seg_{idx:05d}.pts"
        write_pts_file(ptsf, pts)
        seg = Segment(idx, video, ptsf, profile.camera.fps, n, camera_settings(profile))
        return seg, t, gidx

    def _run(self, profile: Profile, out_dir: Path, on_segment: OnSegment) -> None:
        cap, fps = profile.capture, profile.camera.fps
        idx, gidx, t = 0, 0, time.monotonic_ns()
        while True:
            started = time.monotonic()
            stopped = self._stop.wait(cap.segment_s / self.speed)
            if stopped:  # final partial segment
                elapsed = (time.monotonic() - started) * self.speed
                n = max(3, int(fps * elapsed))
            else:
                n = round(fps * cap.segment_s)
            seg, t, gidx = self._segment(profile, out_dir, idx, n, t, gidx)
            on_segment(seg)
            idx += 1
            if stopped:
                return


class PiCamera:  # pragma: no cover - needs a Raspberry Pi; UNVERIFIED (see module docstring)
    """picamera2 driver: fixed controls, segmented recording, pts from SensorTimestamp."""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(
        self, profile: Profile, out_dir: Path, on_segment: OnSegment, on_error: OnError
    ) -> None:
        if profile.camera.encoder == "raw_y":
            raise NotImplementedError("raw_y is for short takes only; pending ADR 0001")
        self._stop.clear()
        out_dir.mkdir(parents=True, exist_ok=True)
        self._thread = threading.Thread(
            target=self._run, args=(profile, out_dir, on_segment, on_error), daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=15)

    def _run(self, profile: Profile, out_dir: Path, on_segment: OnSegment, on_error: OnError):
        try:
            from picamera2 import Picamera2
            from picamera2.encoders import H264Encoder, MJPEGEncoder
            from picamera2.outputs import FileOutput
        except ImportError as exc:
            on_error(f"picamera2 not available: {exc}")
            return
        c = profile.camera
        cam = Picamera2()
        try:
            controls = {
                "AfMode": 0,  # manual focus
                "LensPosition": c.lens_position,
                "AeEnable": False,
                "ExposureTime": c.shutter_us,
                "AnalogueGain": c.analogue_gain,
                "AwbEnable": False,
                "ColourGains": c.colour_gains,
                "FrameDurationLimits": (c.frame_duration_us, c.frame_duration_us),
                "NoiseReductionMode": 0,
            }
            kw: dict[str, Any] = {
                "main": {"size": (c.width, c.height), "format": "YUV420"},
                "controls": controls,
                "buffer_count": 12,
            }
            if c.lores:
                kw["lores"] = {"size": (c.lores.width, c.lores.height), "format": "YUV420"}
            cam.configure(cam.create_video_configuration(**kw))

            lock = threading.Lock()
            frames: list[int] = []

            def on_request(request) -> None:
                ts = request.get_metadata()["SensorTimestamp"]
                with lock:
                    frames.append(ts)

            cam.post_callback = on_request
            if c.encoder == "libav_h264":
                encoder: Any = H264Encoder(bitrate=12_000_000, repeat=True, iperiod=int(c.fps))
            else:
                encoder = MJPEGEncoder(bitrate=40_000_000)
            out = FileOutput()
            encoder.output = out
            cam.start_encoder(encoder)
            cam.start()
            idx, deadline = 0, time.monotonic() + profile.capture.segment_s
            ext = "h264" if c.encoder == "libav_h264" else "mjpeg"
            video = out_dir / f"seg_{idx:05d}.{ext}"
            out.fileoutput = str(video)
            out.start()
            settings = camera_settings(profile)
            while True:
                stopped = self._stop.wait(max(0.0, deadline - time.monotonic()))
                out.stop()
                with lock:
                    pts, frames[:] = list(frames), []
                ptsf = out_dir / f"seg_{idx:05d}.pts"
                if pts:
                    write_pts_file(ptsf, pts)
                    on_segment(Segment(idx, video, ptsf, c.fps, len(pts), settings))
                if stopped:
                    break
                idx += 1
                deadline += profile.capture.segment_s
                video = out_dir / f"seg_{idx:05d}.{ext}"
                out.fileoutput = str(video)
                out.start()
                settings = camera_settings(profile)
            cam.stop_encoder()
            cam.stop()
        except Exception as exc:
            log.exception("camera failure")
            on_error(f"camera failure: {exc}")
        finally:
            cam.close()


def make_camera(kind: str) -> CameraDriver:
    return PiCamera() if kind == "pi" else SimulatedCamera(speed=1.0)
