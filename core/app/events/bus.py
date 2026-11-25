"""Internal event bus. The MQTT/Dramatiq implementation lives in queue.py (step 5)."""

from __future__ import annotations

import logging
from typing import Protocol

from fitlab_sdk.events import LabEvent

log = logging.getLogger(__name__)


class EventBus(Protocol):
    def emit(self, event: LabEvent) -> None: ...


class LoggingBus:
    """Default bus: records events (used in tests and when no broker is configured)."""

    def __init__(self) -> None:
        self.events: list[LabEvent] = []

    def emit(self, event: LabEvent) -> None:
        self.events.append(event)
        log.info("event %s session=%s", event.name, event.session_id)


class CommandPublisher(Protocol):
    def send(self, station_id: str, cmd: str, session_id: str | None, args: dict) -> None: ...


class LoggingPublisher:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    def send(self, station_id: str, cmd: str, session_id: str | None, args: dict) -> None:
        self.sent.append(
            {"station": station_id, "cmd": cmd, "session_id": session_id, "args": args}
        )
        log.info("cmd %s -> %s", cmd, station_id)
