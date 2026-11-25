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

TEMP = "lab/pi5/telemetry/bme280/temperature_c"


def _msg(**kw):
    return json.dumps({"schema": 1, "ts_ns": time.time_ns(), **kw}).encode()


def _session(client, station="pi5", start=True):
    a = client.post("/api/v1/athletes", json={"alias": f"a-{uuid.uuid4().hex[:8]}"}).json()
    client.put(f"/api/v1/stations/{station}", json={"id": station, "name": station})
    s = client.post(
        "/api/v1/sessions",
        json={"athlete_id": a["id"], "station_id": station, "module_id": "jumps"},
    ).json()
    if start:
        client.post(f"/api/v1/sessions/{s['id']}/start")
    return s["id"]


def _rows(client):
    with client.app.state.session_factory() as db:
        return db.execute(select(timeseries)).all()


def test_status_message_upserts_station(client):
    f = client.app.state.session_factory
    msg = _msg(online=True, profile="jumps", clock_offset_ms=0.4)
    handle_message("lab/pi5/status", msg, f, LiveHub())
    with f() as db:
        st = db.get(Station, "pi5")
        assert st.profile == "jumps" and st.clock_offset_ms == 0.4 and st.last_seen


def test_telemetry_is_stored_only_for_a_running_session_of_that_station(client):
    f, sid = client.app.state.session_factory, _session(client)
    handle_message(TEMP, _msg(session_id=sid, value=22.5), f, LiveHub())
    handle_message(TEMP, _msg(session_id=None, value=99.0), f, LiveHub())  # no session
    handle_message(TEMP, _msg(session_id=sid, value="bad"), f, LiveHub())  # not a number
    handle_message(TEMP, _msg(session_id=sid, value=True), f, LiveHub())  # bool is not a number
    handle_message(TEMP, _msg(session_id=str(uuid.uuid4()), value=1.0), f, LiveHub())  # unknown
    handle_message(TEMP, _msg(session_id="nope", value=1.0), f, LiveHub())  # malformed
    rows = _rows(client)
    assert len(rows) == 1 and rows[0].value == 22.5 and rows[0].channel == "temperature_c"


def test_telemetry_cannot_be_injected_into_another_stations_session(client):
    f = client.app.state.session_factory
    victim = _session(client, station="pi5")
    _session(client, station="pi6")
    # station pi6 (authenticated by the broker as such) names pi5's session
    handle_message(
        "lab/pi6/telemetry/bme280/temperature_c", _msg(session_id=victim, value=5), f, LiveHub()
    )
    assert _rows(client) == []


def test_telemetry_rejected_when_session_not_running(client):
    f = client.app.state.session_factory
    created = _session(client, start=False)
    handle_message(TEMP, _msg(session_id=created, value=1.0), f, LiveHub())
    closed = _session(client)
    client.post(f"/api/v1/sessions/{closed}/stop")
    handle_message(TEMP, _msg(session_id=closed, value=1.0), f, LiveHub())
    assert _rows(client) == []


def test_live_data_is_not_forwarded_for_foreign_sessions_and_topic_is_not_spoofable(client):
    f, hub = client.app.state.session_factory, LiveHub()
    sid = _session(client, station="pi5")
    q = hub.subscribe(sid)
    handle_message("lab/pi6/live/strength_vbt", _msg(session_id=sid, mcv=9.9), f, hub)
    assert q.empty()  # pi6 does not own the session
    handle_message(
        "lab/pi5/live/strength_vbt", _msg(session_id=sid, mcv=0.6, topic="spoofed"), f, hub
    )
    got = q.get_nowait()
    assert got["mcv"] == 0.6 and got["topic"] == "lab/pi5/live/strength_vbt"


def test_bad_payload_is_ignored(client):
    handle_message("lab/pi5/status", b"not json", client.app.state.session_factory, LiveHub())
    handle_message("other/topic", b"{}", client.app.state.session_factory, LiveHub())


def test_stop_session_writes_env_summary(client):
    sid, f = _session(client), client.app.state.session_factory
    for v in (20.0, 22.0):
        handle_message(TEMP, _msg(session_id=sid, value=v), f, LiveHub())
    r = client.post(f"/api/v1/sessions/{sid}/stop").json()
    assert r["env_summary"]["temperature_c"] == {"mean": 21.0, "min": 20.0, "max": 22.0, "n": 2}


def test_dramatiq_bus_routes_by_manifest_subscriptions(client):
    reg = ModuleRegistry()
    reg.load(client.app.state.settings.modules_dir)
    broker = StubBroker()
    dramatiq.set_broker(broker)
    bus = DramatiqBus(broker, reg)
    bus.emit(LabEvent(name="fit.imported", ts_ns=1, session_id="s1"))  # only biomech
    assert broker.queues["biomech"].qsize() == 1
    assert "strength_vbt" not in broker.queues or broker.queues["strength_vbt"].qsize() == 0
    bus.emit(LabEvent(name="clip.uploaded", ts_ns=1, session_id="s1"))
    assert {q for q in broker.queues if broker.queues[q].qsize()} == {
        "biomech",
        "jumps",
        "strength_vbt",
    }


def _ticket(client, sid):
    return client.post(f"/api/v1/sessions/{sid}/ws-ticket").json()["ticket"]


def test_websocket_with_ticket_receives_live_messages(client):
    sid, f = _session(client), client.app.state.session_factory
    anon = TestClient(client.app)  # a browser: no API key, only the ticket
    with anon.websocket_connect(f"/ws/live/{sid}?ticket={_ticket(client, sid)}") as ws:
        msg = _msg(session_id=sid, rep=1, mcv=0.61, provisional=True)
        handle_message("lab/pi5/live/strength_vbt", msg, f, client.app.state.hub)
        got = ws.receive_json()
    assert got["mcv"] == 0.61 and got["provisional"] is True


def test_websocket_denied_without_credentials(client):
    sid = _session(client)
    anon = TestClient(client.app)
    for url in (f"/ws/live/{sid}", f"/ws/live/{sid}?ticket=bogus", f"/ws/live/{sid}?key=test-key"):
        with pytest.raises(WebSocketDisconnect), anon.websocket_connect(url):
            pass


def test_ticket_is_single_use_and_bound_to_its_session(client):
    s1, s2 = _session(client), _session(client)
    anon = TestClient(client.app)
    t = _ticket(client, s1)
    with pytest.raises(WebSocketDisconnect), anon.websocket_connect(f"/ws/live/{s2}?ticket={t}"):
        pass  # wrong session (and the ticket is now burned)
    with pytest.raises(WebSocketDisconnect), anon.websocket_connect(f"/ws/live/{s1}?ticket={t}"):
        pass  # already consumed
    t2 = _ticket(client, s1)
    with anon.websocket_connect(f"/ws/live/{s1}?ticket={t2}"):
        pass
    with pytest.raises(WebSocketDisconnect), anon.websocket_connect(f"/ws/live/{s1}?ticket={t2}"):
        pass  # reuse after a successful connect


def test_ticket_expires(client, monkeypatch):
    sid = _session(client)
    t = _ticket(client, sid)
    now = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: now + 31)
    anon = TestClient(client.app)
    with pytest.raises(WebSocketDisconnect), anon.websocket_connect(f"/ws/live/{sid}?ticket={t}"):
        pass


def test_ticket_endpoint_requires_api_key(client):
    sid = _session(client)
    assert TestClient(client.app).post(f"/api/v1/sessions/{sid}/ws-ticket").status_code == 401


def test_settings_default_is_closed(monkeypatch):
    for var in ("API_KEY", "AUTH_DISABLED", "MQTT_ENABLED", "QUEUE_ENABLED"):
        monkeypatch.delenv(var, raising=False)
    s = Settings(_env_file=None)
    assert s.auth_disabled is False and s.mqtt_enabled is False
