import json
import time
import uuid

import dramatiq
import pytest
from app.config import Settings
from app.events.handlers import handle_message
from app.events.live import LiveHub
from app.events.queue import DramatiqBus
from app.models import Station, timeseries
from app.modules.registry import ModuleRegistry
from dramatiq.brokers.stub import StubBroker
from fastapi.testclient import TestClient
from fitlab_sdk.events import LabEvent
from sqlalchemy import select
from starlette.websockets import WebSocketDisconnect

from .conftest import API_KEY


def _msg(**kw):
    return json.dumps({"schema": 1, "ts_ns": time.time_ns(), **kw}).encode()


def test_status_message_upserts_station(client):
    f = client.app.state.session_factory
    handle_message(
        "lab/pi5/status",
        _msg(online=True, profile="jumps", clock_offset_ms=0.4),
        f,
        LiveHub(),
    )
    with f() as db:
        st = db.get(Station, "pi5")
        assert st.profile == "jumps" and st.clock_offset_ms == 0.4 and st.last_seen


def test_telemetry_is_stored_only_inside_a_session(client):
    f, sid = client.app.state.session_factory, str(uuid.uuid4())
    topic = "lab/pi5/telemetry/bme280/temperature_c"
    handle_message(topic, _msg(session_id=sid, value=22.5), f, LiveHub())
    handle_message(topic, _msg(session_id=None, value=99.0), f, LiveHub())
    handle_message(topic, _msg(session_id=sid, value="bad"), f, LiveHub())
    with f() as db:
        rows = db.execute(select(timeseries)).all()
    assert len(rows) == 1 and rows[0].value == 22.5 and rows[0].channel == "temperature_c"


def test_bad_payload_is_ignored(client):
    handle_message("lab/pi5/status", b"not json", client.app.state.session_factory, LiveHub())
    handle_message("other/topic", b"{}", client.app.state.session_factory, LiveHub())


def test_stop_session_writes_env_summary(client):
    a = client.post("/api/v1/athletes", json={"alias": "env"}).json()
    client.put("/api/v1/stations/pi5", json={"id": "pi5", "name": "Pi"})
    s = client.post(
        "/api/v1/sessions",
        json={"athlete_id": a["id"], "station_id": "pi5", "module_id": "jumps"},
    ).json()
    client.post(f"/api/v1/sessions/{s['id']}/start")
    f = client.app.state.session_factory
    for v in (20.0, 22.0):
        handle_message(
            "lab/pi5/telemetry/bme280/temperature_c",
            _msg(session_id=s["id"], value=v),
            f,
            LiveHub(),
        )
    r = client.post(f"/api/v1/sessions/{s['id']}/stop").json()
    assert r["env_summary"]["temperature_c"] == {"mean": 21.0, "min": 20.0, "max": 22.0, "n": 2}


def test_dramatiq_bus_routes_by_manifest_subscriptions(client):
    reg = ModuleRegistry()
    reg.load(client.app.state.settings.modules_dir)
    broker = StubBroker()
    dramatiq.set_broker(broker)
    DramatiqBus(broker, reg).emit(
        LabEvent(name="fit.imported", ts_ns=1, session_id="s1")
    )  # only biomech subscribes to fit.imported
    assert broker.queues["biomech"].qsize() == 1
    assert "strength_vbt" not in broker.queues or broker.queues["strength_vbt"].qsize() == 0
    DramatiqBus(broker, reg).emit(LabEvent(name="clip.uploaded", ts_ns=1, session_id="s1"))
    assert {q for q in broker.queues if broker.queues[q].qsize()} == {
        "biomech",
        "jumps",
        "strength_vbt",
    }


def test_websocket_receives_live_messages_and_requires_key(client):
    sid = "11111111-1111-1111-1111-111111111111"
    f = client.app.state.session_factory
    with client.websocket_connect(f"/ws/live/{sid}?key={API_KEY}") as ws:
        handle_message(
            "lab/pi5/live/strength_vbt",
            _msg(session_id=sid, rep=1, mcv=0.61, provisional=True),
            f,
            client.app.state.hub,
        )
        got = ws.receive_json()
    assert got["mcv"] == 0.61 and got["provisional"] is True
    anon = TestClient(client.app)
    with pytest.raises(WebSocketDisconnect), anon.websocket_connect(f"/ws/live/{sid}"):
        pass  # handshake denied without the API key


def test_settings_default_is_closed():
    s = Settings()
    assert s.auth_disabled is False and s.mqtt_enabled is False
