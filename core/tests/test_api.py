import io
import uuid


def _setup(client):
    a = client.post("/api/v1/athletes", json={"alias": "atleta1", "mass_kg": 80}).json()
    client.put("/api/v1/stations/pi5", json={"id": "pi5", "name": "Pi 5 móvil"})
    return a["id"]


def test_modules_registry_lists_three(client):
    ids = {m["id"] for m in client.get("/api/v1/modules").json()}
    assert ids == {"strength_vbt", "jumps", "biomech"}


def test_athlete_alias_unique(client):
    assert client.post("/api/v1/athletes", json={"alias": "x"}).status_code == 201
    assert client.post("/api/v1/athletes", json={"alias": "x"}).status_code == 409


def test_session_validates_module_and_protocol(client):
    aid = _setup(client)
    base = {"athlete_id": aid, "station_id": "pi5"}
    assert client.post("/api/v1/sessions", json={**base, "module_id": "nope"}).status_code == 422
    bad = {**base, "module_id": "strength_vbt", "protocol_id": "nope"}
    assert client.post("/api/v1/sessions", json=bad).status_code == 422
    ok = {**base, "module_id": "strength_vbt", "protocol_id": "training_set"}
    assert client.post("/api/v1/sessions", json=ok).status_code == 201


def test_session_start_stop_publishes_cmd_and_events(client):
    aid = _setup(client)
    s = client.post(
        "/api/v1/sessions",
        json={"athlete_id": aid, "station_id": "pi5", "module_id": "jumps", "protocol_id": "cmj"},
    ).json()
    r = client.post(f"/api/v1/sessions/{s['id']}/start")
    assert r.status_code == 200 and r.json()["status"] == "running"
    assert client.post(f"/api/v1/sessions/{s['id']}/start").status_code == 409
    r = client.post(f"/api/v1/sessions/{s['id']}/stop")
    assert r.json()["status"] == "closed"
    assert [c["cmd"] for c in client.pub.sent] == ["start_session", "stop_session"]
    assert client.pub.sent[0]["args"]["profile"] == "jumps"  # manifest edge_profile
    assert [e.name for e in client.bus.events] == ["session.started", "session.closed"]


def test_media_upload_stores_file_and_emits_event(client):
    aid = _setup(client)
    s = client.post(
        "/api/v1/sessions", json={"athlete_id": aid, "station_id": "pi5", "module_id": "jumps"}
    ).json()
    r = client.post(
        "/api/v1/media",
        data={
            "session_id": s["id"],
            "kind": "raw_video",
            "fps_nominal": "120",
            "segment_index": "0",
        },
        files={
            "file": ("seg0.h264", io.BytesIO(b"abc" * 100)),
            "pts": ("pts.txt", io.BytesIO(b"0\n8333333\n")),
        },
    )
    assert r.status_code == 201
    body = r.json()
    import hashlib

    assert body["sha256"] == hashlib.sha256(b"abc" * 100).hexdigest()
    assert body["pts_uri"]
    assert client.bus.events[-1].name == "clip.uploaded"
    assert len(client.get("/api/v1/media", params={"session_id": s["id"]}).json()) == 1


def test_media_rejects_unknown_session_and_kind(client):
    f = {"file": ("a.bin", io.BytesIO(b"x"))}
    assert (
        client.post(
            "/api/v1/media", data={"session_id": str(uuid.uuid4()), "kind": "raw_video"}, files=f
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/media",
            data={"session_id": str(uuid.uuid4()), "kind": "zip"},
            files={"file": ("a.bin", io.BytesIO(b"x"))},
        ).status_code
        == 422
    )


def test_api_requires_key(client):
    from fastapi.testclient import TestClient

    anon = TestClient(client.app)
    assert anon.get("/api/v1/modules").status_code == 401
    assert anon.get("/api/v1/modules", headers={"X-API-Key": "wrong"}).status_code == 401
    assert anon.get("/healthz").status_code == 200


def test_app_refuses_to_start_without_key(tmp_path, monkeypatch):
    import pytest
    from app.config import Settings
    from app.main import create_app

    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("AUTH_DISABLED", raising=False)
    cfg = Settings(
        _env_file=None,  # hermetic: ignore a developer's real .env
        database_url="sqlite+pysqlite:///:memory:",
        storage_dir=tmp_path,
    )
    with pytest.raises(RuntimeError):
        create_app(cfg)


def test_upload_size_limit_returns_413_and_leaves_no_file(client, tmp_path):
    aid = _setup(client)
    s = client.post(
        "/api/v1/sessions", json={"athlete_id": aid, "station_id": "pi5", "module_id": "jumps"}
    ).json()
    client.app.state.settings.max_upload_mb = 1
    big = io.BytesIO(b"\0" * (2 * 1024 * 1024))
    r = client.post(
        "/api/v1/media",
        data={"session_id": s["id"], "kind": "raw_video"},
        files={"file": ("big.h264", big)},
    )
    assert r.status_code == 413
    assert not list((tmp_path / "media").rglob("media.*"))
    assert client.get("/api/v1/media", params={"session_id": s["id"]}).json() == []


def test_media_trial_must_belong_to_session(client):
    from app.models import Trial

    aid = _setup(client)

    def mk():
        body = {"athlete_id": aid, "station_id": "pi5", "module_id": "jumps"}
        return client.post("/api/v1/sessions", json=body).json()

    s1, s2 = mk(), mk()
    with client.app.state.session_factory() as db:
        t = Trial(session_id=uuid.UUID(s1["id"]), kind="jump", index=0)
        db.add(t)
        db.commit()
        tid = str(t.id)
    f = {"file": ("a.bin", io.BytesIO(b"x"))}
    bad = client.post(
        "/api/v1/media",
        data={"session_id": s2["id"], "kind": "raw_video", "trial_id": tid},
        files=f,
    )
    assert bad.status_code == 422
    f = {"file": ("a.bin", io.BytesIO(b"x"))}
    ok = client.post(
        "/api/v1/media",
        data={
            "session_id": s1["id"],
            "kind": "raw_video",
            "trial_id": tid,
            "station_id": "spoofed",
        },
        files=f,
    )
    assert ok.status_code == 201
    assert ok.json()["meta"]["station_id"] == "pi5"  # client-supplied station_id ignored


def test_dashboard_served_at_root_without_shadowing_the_api(tmp_path):
    from app.config import Settings
    from app.main import create_app
    from fastapi.testclient import TestClient

    (tmp_path / "index.html").write_text("<title>Fitness Lab</title>")
    s = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        storage_dir=tmp_path / "m",
        log_json=False,
        api_key="k",
        dashboard_dir=tmp_path,
    )
    with TestClient(create_app(s, create_tables=True)) as c:
        assert "Fitness Lab" in c.get("/").text
        assert c.get("/healthz").json() == {"status": "ok"}
        assert c.get("/api/v1/modules").status_code == 401  # API still protected
