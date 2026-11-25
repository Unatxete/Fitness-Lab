"""Pure MQTT message handling (CLAUDE.md §9.1); no broker needed to test it."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

from sqlalchemy import insert
from sqlalchemy.orm import Session, sessionmaker

from app.events.live import LiveHub
from app.models import Station, timeseries

log = logging.getLogger(__name__)

SUBSCRIPTIONS = [
    ("lab/+/status", 1),
    ("lab/+/events", 1),
    ("lab/+/telemetry/#", 0),
    ("lab/+/live/#", 1),
]


def _ts(payload: dict) -> datetime:
    ns = payload.get("ts_ns")
    if isinstance(ns, int) and ns > 0:
        return datetime.fromtimestamp(ns / 1e9, UTC)
    return datetime.now(UTC)


def handle_message(topic: str, raw: bytes, factory: sessionmaker[Session], hub: LiveHub) -> None:
    parts = topic.split("/")
    if len(parts) < 3 or parts[0] != "lab":
        return
    station_id, kind = parts[1], parts[2]
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError("payload is not an object")
    except ValueError:
        log.warning("bad payload on %s", topic)
        return

    if kind == "status":
        with factory() as db:
            st = db.get(Station, station_id) or Station(id=station_id, name=station_id)
            st.last_seen = _ts(payload)
            if payload.get("profile") is not None:
                st.profile = payload["profile"]
            if payload.get("clock_offset_ms") is not None:
                st.clock_offset_ms = float(payload["clock_offset_ms"])
            db.add(st)
            db.commit()
    elif kind == "telemetry" and len(parts) == 5:
        sid, value = payload.get("session_id"), payload.get("value")
        if sid is None or not isinstance(value, int | float):
            return  # telemetry outside a session is not stored
        with factory() as db:
            db.execute(
                insert(timeseries).values(
                    time=_ts(payload),
                    session_id=_uuid(sid),
                    device_id=parts[3],
                    channel=parts[4],
                    value=float(value),
                )
            )
            db.commit()
    elif kind in ("live", "events") and payload.get("session_id"):
        hub.publish(str(payload["session_id"]), {"topic": topic, **payload})


def _uuid(v: str):
    import uuid

    return uuid.UUID(str(v))
