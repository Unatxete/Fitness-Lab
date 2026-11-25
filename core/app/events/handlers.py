"""Pure MQTT message handling (CLAUDE.md §9.1); no broker needed to test it.

Trust model: the topic's station id is authenticated by the broker (per-station
credentials + ACL, see infra/mosquitto/acl). Payload fields are NOT trusted: a
session_id in a payload is only honoured if that session belongs to the topic's
station and is currently running.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import insert
from sqlalchemy.orm import Session, sessionmaker

from app.events.live import LiveHub
from app.models import Session as LabSession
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


def _running_session_id(db: Session, raw_id: object, station_id: str) -> uuid.UUID | None:
    """The session id if it is running on this station, else None."""
    try:
        sid = uuid.UUID(str(raw_id))
    except ValueError:
        return None
    s = db.get(LabSession, sid)
    if s is None or s.station_id != station_id or s.status != "running":
        log.warning("rejected message: session %s not running on station %s", raw_id, station_id)
        return None
    return sid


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
        raw_sid, value = payload.get("session_id"), payload.get("value")
        if raw_sid is None or not isinstance(value, int | float) or isinstance(value, bool):
            return  # telemetry outside a session is not stored
        with factory() as db:
            sid = _running_session_id(db, raw_sid, station_id)
            if sid is None:
                return
            db.execute(
                insert(timeseries).values(
                    time=_ts(payload),
                    session_id=sid,
                    device_id=parts[3],
                    channel=parts[4],
                    value=float(value),
                )
            )
            db.commit()
    elif kind in ("live", "events") and payload.get("session_id"):
        with factory() as db:
            sid = _running_session_id(db, payload["session_id"], station_id)
        if sid is not None:
            # topic last so a payload cannot spoof it
            hub.publish(str(sid), {**payload, "topic": topic})
