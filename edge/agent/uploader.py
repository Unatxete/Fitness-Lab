"""Segment upload with retries (CLAUDE.md §9.3, §11)."""

from __future__ import annotations

import json
import logging
import ssl
import time
from collections.abc import Callable

import httpx

from agent.drivers.camera import Segment

log = logging.getLogger(__name__)


class UploadRejected(Exception):
    """The server refused the segment for a reason retrying cannot fix (4xx)."""


class UploadError(Exception):
    """Network/server trouble persisted after all retries; the segment is kept."""


class Uploader:
    def __init__(
        self,
        api_url: str,
        api_key: str,
        client: httpx.Client | None = None,
        verify: ssl.SSLContext | bool = True,
        retries: int = 4,
        backoff_s: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._url = f"{api_url.rstrip('/')}/api/v1/media"
        self._client = client or httpx.Client(
            timeout=httpx.Timeout(60.0, connect=10.0), verify=verify
        )
        self._headers = {"X-API-Key": api_key}
        self._retries, self._backoff, self._sleep = retries, backoff_s, sleep

    def upload(self, session_id: str, seg: Segment, kind: str = "raw_video") -> None:
        data = {
            "session_id": session_id,
            "kind": kind,
            "fps_nominal": str(seg.fps_nominal),
            "segment_index": str(seg.index),
            "camera_settings": json.dumps(seg.settings),
        }
        last: Exception | None = None
        for attempt in range(self._retries + 1):
            try:
                with open(seg.video_path, "rb") as v, open(seg.pts_path, "rb") as p:
                    files = {"file": (seg.video_path.name, v), "pts": (seg.pts_path.name, p)}
                    r = self._client.post(self._url, data=data, files=files, headers=self._headers)
            except httpx.HTTPError as exc:
                last = exc
            else:
                if r.status_code < 300:
                    return
                if r.status_code < 500 and r.status_code != 429:
                    raise UploadRejected(f"HTTP {r.status_code}: {r.text[:200]}")
                last = UploadError(f"HTTP {r.status_code}")
            if attempt < self._retries:
                delay = min(self._backoff * 2**attempt, 30.0)
                log.warning(
                    "upload of segment %s failed (%s); retry in %.1fs", seg.index, last, delay
                )
                self._sleep(delay)
        raise UploadError(f"segment {seg.index} not uploaded: {last}")
