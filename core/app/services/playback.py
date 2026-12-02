"""Remux raw recorder segments into MP4 so a browser can play them.

Raw H.264/MJPEG elementary streams are not playable in <video>. H.264 is stream-copied
(no re-encode, fast); MJPEG is re-encoded. The container timing uses the nominal fps for
playback only; measurement always uses the pts file, never this MP4.
"""

from __future__ import annotations

import io
import logging
import os
import subprocess
import threading
from pathlib import Path

from app.models import MediaAsset
from app.services.storage import Storage

log = logging.getLogger(__name__)
FFMPEG_TIMEOUT_S = 120


class PlaybackError(Exception):
    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.status = status


def _command(src: Path, dst: Path, fmt: str, fps: float) -> list[str]:
    head = [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        fmt,
        "-framerate",
        f"{fps:g}",
        "-i",
        str(src),
    ]
    if fmt == "h264":
        codec = ["-c:v", "copy"]
    else:  # mjpeg
        codec = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    return [*head, *codec, "-movflags", "+faststart", "-f", "mp4", str(dst)]


_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(asset_id: object) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(str(asset_id), threading.Lock())


def ensure_mp4(storage: Storage, asset: MediaAsset) -> Path:
    """Return the local path of the playable MP4, creating it on first use.

    The MP4 is written to a temporary file and renamed atomically, under a per-asset lock,
    so concurrent requests never see (or serve) a half-written file.
    """
    ext = asset.uri.rsplit(".", 1)[-1].lower()
    fmt = {"h264": "h264", "mjpeg": "mjpeg"}.get(ext)
    if fmt is None:
        raise PlaybackError(f"{ext!r} files are not playable", status=415)
    key = f"{asset.session_id}/{asset.id}/playback.mp4"
    with _lock_for(asset.id):
        if storage.exists(key):
            return storage.local_path(key)
        src = storage.local_path(asset.uri)
        tmp_key = f"{asset.session_id}/{asset.id}/playback.part"
        storage.save(tmp_key, io.BytesIO(b""))  # reserve the path inside the storage root
        tmp, final = storage.local_path(tmp_key), storage.local_path(key)
        try:
            run = subprocess.run(
                _command(src, tmp, fmt, asset.fps_nominal or 30.0),
                capture_output=True,
                text=True,
                timeout=FFMPEG_TIMEOUT_S,
                check=False,
            )
        except FileNotFoundError:
            tmp.unlink(missing_ok=True)
            raise PlaybackError("ffmpeg is not installed on the server") from None
        except subprocess.TimeoutExpired:
            tmp.unlink(missing_ok=True)
            raise PlaybackError("ffmpeg timed out") from None
        if run.returncode != 0 or tmp.stat().st_size == 0:
            tmp.unlink(missing_ok=True)
            log.error("ffmpeg failed for %s: %s", asset.id, run.stderr[-300:])
            raise PlaybackError("could not remux the segment (corrupt or unsupported stream)")
        os.replace(tmp, final)
        return final
