import json
import time

from agent.uploader import UploadError, UploadRejected


class FakeUploader:
    """Records uploads; can be told to fail like a dead network or a rejecting server."""

    def __init__(self, mode: str = "ok") -> None:
        self.mode, self.sent = mode, []

    def upload(self, session_id, seg, kind="raw_video"):
        if self.mode == "down":
            raise UploadError("network down")
        if self.mode == "reject":
            raise UploadRejected("HTTP 404")
        self.sent.append((session_id, seg.index, seg.frames))


class FakeLink:
    def __init__(self) -> None:
        self.msgs: list[tuple[str, dict, int, bool]] = []

    def publish(self, topic, payload, qos=0, retain=False):
        self.msgs.append((topic, json.loads(payload), qos, retain))

    def on(self, topic_suffix):
        return [m[1] for m in self.msgs if m[0].endswith(topic_suffix)]


def wait_for(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False
