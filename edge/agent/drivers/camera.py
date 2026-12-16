"""Camera drivers (CLAUDE.md §11).

`SimulatedCamera` lets the whole pipeline run on a development machine.
`PiCamera` drives the IMX708 through picamera2. It is tested only against a fake picamera2:
do not assume it works on a Pi until the hardware checks of section 15 are recorded.

Both emit one `Segment` every `segment_s` seconds. The pts file uses the same
"timecode format v2" as `rpicam-vid --save-pts` (milliseconds, one frame per line).
"""

from __future__ import annotations

import contextlib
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
STALL_S = 2.0  # no frame for this long while recording = the camera pipeline has stalled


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


class SegmentWriter:
    """Splits an encoded stream into segment files, cutting only on keyframes.

    Every segment starts with a keyframe (so it decodes on its own) and its pts list holds
    exactly the frames written to it, in order: video and pts agree by construction.
    The cut is decided on the frames' own timestamps (never on 1/fps or wall-clock time).
    Plain Python, so it is tested without picamera2.
    """

    def __init__(
        self,
        out_dir: Path,
        ext: str,
        segment_s: float,
        fps: float,
        settings: Callable[[], dict[str, Any]],
        on_segment: OnSegment,
    ) -> None:
        self._dir, self._ext, self._fps = out_dir, ext, fps
        self._segment_ns = int(segment_s * 1e9)
        self._settings_fn, self._on_segment = settings, on_segment
        self._idx = 0
        self._file: Any = None
        self._video: Path | None = None
        self._pts: list[int] = []
        self._t0 = 0
        self._settings: dict[str, Any] = {}

    def write(self, data: bytes, keyframe: bool, ts_ns: int) -> None:
        if self._file is not None and keyframe and ts_ns - self._t0 >= self._segment_ns:
            self._finish()
        if self._file is None:
            if not keyframe:
                return  # a segment cannot start mid-GOP: it would not decode
            self._open(ts_ns)
        self._file.write(data)
        self._pts.append(ts_ns)

    def close(self) -> None:
        """Flush the last (possibly short) segment. Safe to call more than once."""
        if self._file is not None:
            self._finish()

    def _open(self, ts_ns: int) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        self._video = self._dir / f"seg_{self._idx:05d}.{self._ext}"
        self._file = self._video.open("wb")
        self._t0 = ts_ns
        self._settings = self._settings_fn()  # fresh clock offset for every clip (§11)

    def _finish(self) -> None:
        self._file.close()
        video, pts = self._video, self._pts
        self._file, self._video, self._pts = None, None, []
        assert video is not None
        if pts:
            ptsf = video.with_suffix(".pts")
            write_pts_file(ptsf, pts)
            self._on_segment(Segment(self._idx, video, ptsf, self._fps, len(pts), self._settings))
        else:
            video.unlink(missing_ok=True)
        self._idx += 1


class PiCamera:
    """picamera2 driver: fixed controls, segmented recording, pts from SensorTimestamp.

    The picamera2 calls were checked against the real picamera2 0.3.39 on a Pi 5 (encoder and
    Output signatures; the encoder reports timestamps relative to its first frame, hence the
    anchor to SensorTimestamp below). Capturing is tested only against a fake picamera2
    (edge/tests/test_picamera_driver.py): recording with a real camera is still to be recorded
    in CLAUDE.md section 15 and ADR 0001.
    """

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
            from picamera2.encoders import LibavH264Encoder, MJPEGEncoder
            from picamera2.outputs import Output
        except ImportError as exc:
            on_error(f"picamera2 not available: {exc}")
            return
        c = profile.camera
        ext = "h264" if c.encoder == "libav_h264" else "mjpeg"
        writer = SegmentWriter(
            out_dir,
            ext,
            profile.capture.segment_s,
            c.fps,
            lambda: camera_settings(profile),
            on_segment,
        )
        first_sensor_ns: list[int] = []  # first SensorTimestamp, anchors the encoder timestamps
        offset_ns: list[int] = []
        failed = threading.Event()

        class _SegmentOutput(Output):
            """Receives encoded frames from the encoder thread and feeds the SegmentWriter."""

            def outputframe(self, frame, keyframe=True, timestamp=None, packet=None, audio=False):
                if not self.recording or failed.is_set():
                    return
                try:
                    if timestamp is None:
                        ts_ns = time.monotonic_ns()
                    else:
                        # shortcut: assumes the first encoded frame is the first captured one;
                        # the encoder's timestamp may be relative, so anchor it to SensorTimestamp.
                        if not offset_ns:
                            offset_ns.append(
                                first_sensor_ns[0] - timestamp * 1000 if first_sensor_ns else 0
                            )
                        ts_ns = timestamp * 1000 + offset_ns[0]
                    writer.write(bytes(frame), bool(keyframe), ts_ns)
                except Exception as exc:  # disk/RAM full, bad frame... never kill the encoder
                    failed.set()
                    log.exception("segment write failed")
                    on_error(f"segment write failed: {exc}")

            def stop(self):
                super().stop()
                writer.close()

        cam = None
        try:
            cam = Picamera2()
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
            if c.sensor_size:  # pin the sensor mode so 120 fps is not silently capped
                kw["sensor"] = {"output_size": tuple(c.sensor_size), "bit_depth": 10}
            if c.lores:
                kw["lores"] = {"size": (c.lores.width, c.lores.height), "format": "YUV420"}
            cam.configure(cam.create_video_configuration(**kw))

            last_frame = [time.monotonic()]

            def on_request(request) -> None:
                last_frame[0] = time.monotonic()
                if not first_sensor_ns:
                    first_sensor_ns.append(request.get_metadata()["SensorTimestamp"])

            cam.post_callback = on_request
            if c.encoder == "libav_h264":
                # no hardware H.264 on the Pi 5: libav (software). One keyframe per second so
                # segments can be cut often; headers repeated so each segment decodes alone.
                opts: dict[str, Any] = {
                    "bitrate": 12_000_000,
                    "repeat": True,
                    "iperiod": int(c.fps),
                }
                try:
                    encoder: Any = LibavH264Encoder(framerate=int(round(c.fps)), **opts)
                except TypeError:  # older picamera2 without the framerate argument
                    encoder = LibavH264Encoder(**opts)
                encoder.preset = (
                    c.encoder_preset
                )  # x264 preset from the profile (default ultrafast)
            else:
                encoder = MJPEGEncoder(bitrate=40_000_000)
            encoder.output = _SegmentOutput()
            cam.start_encoder(encoder)
            cam.start()
            # watchdog: libcamera can stall ("Camera frontend has timed out") and then no frame
            # arrives; without this the agent would keep "recording" an empty clip until stopped.
            while not self._stop.wait(1.0):
                if time.monotonic() - last_frame[0] > STALL_S:
                    log.error("no frames for %.0f s: camera stalled", STALL_S)
                    on_error(f"camera stalled: no frames for {STALL_S:.0f} s")
                    break
            cam.stop_encoder()
            cam.stop()
        except Exception as exc:
            log.exception("camera failure")
            on_error(f"camera failure: {exc}")
        finally:
            with contextlib.suppress(Exception):
                writer.close()
            if cam is not None:
                with contextlib.suppress(Exception):
                    cam.close()


def make_camera(kind: str) -> CameraDriver:
    return PiCamera() if kind == "pi" else SimulatedCamera(speed=1.0)
