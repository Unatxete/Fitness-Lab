"""Event and MQTT payload types (CLAUDE.md §9)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = 1


def topic_status(station: str) -> str:
    return f"lab/{station}/status"


def topic_cmd(station: str) -> str:
    return f"lab/{station}/cmd"


def topic_events(station: str) -> str:
    return f"lab/{station}/events"


def topic_telemetry(station: str, device: str, channel: str) -> str:
    return f"lab/{station}/telemetry/{device}/{channel}"


def topic_live(station: str, module: str) -> str:
    return f"lab/{station}/live/{module}"


class Payload(BaseModel):
    """Common MQTT payload: {"schema": 1, "ts_ns": int, "session_id": str|null, ...}."""

    model_config = ConfigDict(extra="allow")

    schema_: int = Field(default=SCHEMA_VERSION, alias="schema")
    ts_ns: int
    session_id: str | None = None


class StatusPayload(Payload):
    online: bool
    profile: str | None = None
    clock_offset_ms: float | None = None
    cpu_temp_c: float | None = None
    throttled: str | None = None


class CommandPayload(Payload):
    cmd: str  # start_session, stop_session, set_profile, start_capture, stop_capture
    args: dict[str, Any] = Field(default_factory=dict)


class LabEvent(BaseModel):
    """Internal event delivered to module workers through the job queue."""

    name: str  # session.started, clip.uploaded, trial.closed, ...
    ts_ns: int
    session_id: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
