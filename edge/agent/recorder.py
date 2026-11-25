"""Segmented recording with continuous upload and a RAM budget (CLAUDE.md §3.2, §11).

Video lives in RAM (/dev/shm), never on the SD card. Each finished segment is uploaded
while recording continues and deleted after a successful upload. If pending segments
exceed `max_buffer_mb` (e.g. no network) the recording is stopped and the dashboard is
told, instead of running the Pi out of memory.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fitlab_sdk.timing import analyse_pts

from agent.drivers.camera import CameraDriver, Segment
from agent.profiles import Profile
from agent.uploader import Uploader, UploadError, UploadRejected

log = logging.getLogger(__name__)
OnEvent = Callable[[str, dict[str, Any]], None]


def _read_pts_ns(path: Path) -> list[int]:
    out: list[int] = []
    for line in path.read_text().splitlines():
        if line[:1].isdigit():
            out.append(round(float(line) * 1e6))
    return out


class Recorder:
    def __init__(self, camera: CameraDriver, uploader: Uploader, on_event: OnEvent) -> None:
        self._camera, self._uploader, self._emit = camera, uploader, on_event
        self._q: queue.Queue[Segment | None] = queue.Queue()
        self._worker: threading.Thread | None = None
        self._lock = threading.Lock()
        self._failed: list[Segment] = []
        self._pending_bytes = 0
        self._max_bytes = 0
        self._session_id: str | None = None
        self.recording = False
        self._reset_stats()

    def _reset_stats(self) -> None:
        self.stats = {"segments": 0, "uploaded": 0, "frames": 0, "missing_frames": 0, "lost": 0}

    # -- lifecycle -----------------------------------------------------------
    def start(self, session_id: str, profile: Profile) -> None:
        if self.recording:
            raise RuntimeError("already recording")
        self._reset_stats()
        self._failed.clear()
        self._pending_bytes = 0
        self._max_bytes = profile.capture.max_buffer_mb * 1024 * 1024
        self._session_id = session_id
        self._q = queue.Queue()
        self._worker = threading.Thread(target=self._upload_loop, daemon=True)
        self._worker.start()
        self.recording = True
        self._camera.start(
            profile,
            profile.capture.buffer_dir / session_id,
            self._on_segment,
            self._on_camera_error,
        )
        self._emit("capture.started", {"profile": profile.profile})

    def stop(self) -> dict[str, Any]:
        if not self.recording:
            return dict(self.stats)
        self._camera.stop()  # flushes the last segment
        self._q.put(None)
        if self._worker:
            self._worker.join(timeout=120)
        self._retry_failed(final=True)
        self.recording = False
        s = self.stats
        total = s["frames"] + s["missing_frames"]
        summary = {
            **s,
            "dropped_pct": round(100 * s["missing_frames"] / total, 3) if total else 0.0,
            "unuploaded": len(self._failed),
        }
        self._emit("capture.stopped", summary)
        return summary

    # -- camera thread -------------------------------------------------------
    def _on_segment(self, seg: Segment) -> None:
        self._account(seg)
        with self._lock:
            self._pending_bytes += seg.size_bytes()
            overflow = self._pending_bytes > self._max_bytes
        self._q.put(seg)
        if overflow and self.recording:
            self._emit(
                "capture.error",
                {"reason": "buffer_full", "pending_mb": round(self._pending_bytes / 1048576, 1)},
            )
            # stop from another thread: the camera thread cannot join itself
            threading.Thread(target=self._camera.stop, daemon=True).start()

    def _on_camera_error(self, message: str) -> None:
        self._emit("capture.error", {"reason": "camera", "message": message})

    def _account(self, seg: Segment) -> None:
        self.stats["segments"] += 1
        self.stats["frames"] += seg.frames
        try:
            pts = _read_pts_ns(seg.pts_path)
            if len(pts) >= 3:
                self.stats["missing_frames"] += analyse_pts(pts).missing_frames
        except (OSError, ValueError):
            log.warning("could not analyse pts of segment %s", seg.index)

    # -- uploader thread -----------------------------------------------------
    def _upload_loop(self) -> None:
        while (seg := self._q.get()) is not None:
            self._retry_failed()
            self._send(seg)

    def _send(self, seg: Segment) -> bool:
        assert self._session_id is not None
        try:
            self._uploader.upload(self._session_id, seg)
        except UploadRejected as exc:
            log.error("segment %s rejected: %s", seg.index, exc)
            self._release(seg)
            self.stats["lost"] += 1
            self._emit("capture.error", {"reason": "upload_rejected", "message": str(exc)})
            threading.Thread(target=self._camera.stop, daemon=True).start()
            return False
        except UploadError as exc:
            log.warning("segment %s kept for retry: %s", seg.index, exc)
            self._failed.append(seg)
            return False
        self._release(seg)
        self.stats["uploaded"] += 1
        return True

    def _retry_failed(self, final: bool = False) -> None:
        for seg in list(self._failed):
            self._failed.remove(seg)
            if not self._send(seg) and not final:
                break  # network still down: try again after the next segment
        if final and self._failed:
            log.error(
                "%d segment(s) left in %s", len(self._failed), self._failed[0].video_path.parent
            )

    def _release(self, seg: Segment) -> None:
        with self._lock:
            self._pending_bytes = max(0, self._pending_bytes - seg.size_bytes())
        seg.delete()
