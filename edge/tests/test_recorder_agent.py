import json

import pytest
from agent.drivers.camera import SimulatedCamera
from agent.main import Agent
from agent.recorder import Recorder
from helpers import FakeLink, FakeUploader, wait_for


def _recorder(cam, up, events):
    return Recorder(cam, up, lambda n, d: events.append((n, d)))


def test_segments_are_uploaded_then_deleted_from_ram(profile):
    up, events = FakeUploader(), []
    rec = _recorder(SimulatedCamera(speed=400), up, events)
    rec.start("11111111-1111-1111-1111-111111111111", profile)
    assert wait_for(lambda: len(up.sent) >= 3)
    summary = rec.stop()
    assert summary["uploaded"] == summary["segments"] >= 3 and summary["unuploaded"] == 0
    assert summary["dropped_pct"] == 0.0
    left = list((profile.capture.buffer_dir).rglob("seg_*"))
    assert left == []  # nothing left behind in the buffer
    assert [n for n, _ in events][0] == "capture.started" and events[-1][0] == "capture.stopped"


def test_dropped_frames_are_measured_from_the_pts(profile):
    up, events = FakeUploader(), []
    rec = _recorder(SimulatedCamera(speed=400, drop_every=50), up, events)
    rec.start("11111111-1111-1111-1111-111111111111", profile)
    assert wait_for(lambda: len(up.sent) >= 2)
    summary = rec.stop()
    assert summary["missing_frames"] > 0
    assert summary["dropped_pct"] == pytest.approx(2.0, abs=0.5)  # 1 of every 50 frames


def test_ram_budget_stops_the_recording_when_the_network_is_down(profile):
    cap = profile.capture.model_copy(update={"max_buffer_mb": 1})
    profile = profile.model_copy(update={"capture": cap})
    up, events = FakeUploader("down"), []
    rec = _recorder(SimulatedCamera(speed=400, bytes_per_frame=4000), up, events)
    rec.start("11111111-1111-1111-1111-111111111111", profile)
    assert wait_for(lambda: any(n == "capture.error" for n, _ in events))
    err = next(d for n, d in events if n == "capture.error")
    assert err["reason"] == "buffer_full"
    summary = rec.stop()
    assert summary["unuploaded"] > 0  # kept in RAM for a later retry, not dropped silently


def test_rejected_upload_stops_the_capture(profile):
    up, events = FakeUploader("reject"), []
    rec = _recorder(SimulatedCamera(speed=400), up, events)
    rec.start("11111111-1111-1111-1111-111111111111", profile)
    assert wait_for(lambda: any(d.get("reason") == "upload_rejected" for _, d in events))
    summary = rec.stop()
    assert summary["lost"] >= 1


# --- agent commands --------------------------------------------------------
SID = "22222222-2222-2222-2222-222222222222"


def cmd(name, session_id=None, **args):
    return json.dumps(
        {"schema": 1, "ts_ns": 1, "session_id": session_id, "cmd": name, "args": args}
    ).encode()


@pytest.fixture
def agent(cfg, tmp_path):
    link = FakeLink()
    a = Agent(cfg, link, lambda: SimulatedCamera(speed=400), FakeUploader())
    a.profile = a.profile.model_copy(
        update={
            "capture": a.profile.capture.model_copy(
                update={"buffer_dir": tmp_path / "buf", "segment_s": 1.0}
            )
        }
    )
    yield a
    a.recorder.stop()


def test_start_and_stop_session_records_and_reports(agent):
    agent.handle_command(cmd("start_session", SID, profile="jumps"))
    assert agent.session_id == SID and agent.recorder.recording
    assert agent.link.on("/status")[-1]["recording"] is True
    agent.handle_command(cmd("stop_session", SID))
    assert agent.session_id is None and not agent.recorder.recording
    stopped = [m for m in agent.link.on("/events") if m["event"] == "capture.stopped"]
    assert stopped and stopped[0]["unuploaded"] == 0
    status = agent.link.msgs[-1]
    assert status[0] == "lab/pi5/status" and status[2] == 1 and status[3] is True  # QoS1 retained


def test_commands_are_validated(agent):
    agent.handle_command(b"not json")
    agent.handle_command(cmd("reboot_the_pi"))
    agent.handle_command(cmd("start_session", "not-a-uuid"))
    agent.handle_command(cmd("start_session", SID, profile="../../etc/passwd"))
    agent.handle_command(cmd("set_profile", profile="Nope"))
    reasons = [m["reason"] for m in agent.link.on("/events") if m["event"] == "command.rejected"]
    assert reasons == [
        "unknown command",
        "invalid session_id",
        "unknown or invalid profile",
        "unknown or invalid profile",
    ]
    assert agent.session_id is None and not agent.recorder.recording


def test_second_session_and_foreign_stop_are_rejected(agent):
    agent.handle_command(cmd("start_session", SID))
    agent.handle_command(cmd("start_session", "33333333-3333-3333-3333-333333333333"))
    agent.handle_command(cmd("stop_session", "33333333-3333-3333-3333-333333333333"))
    assert agent.session_id == SID and agent.recorder.recording
    assert len([m for m in agent.link.on("/events") if m["event"] == "command.rejected"]) == 2


def test_profile_cannot_change_while_recording(agent):
    agent.handle_command(cmd("start_session", SID))
    agent.handle_command(cmd("set_profile", profile="strength_vbt"))
    assert agent.profile.profile == "jumps"
    agent.handle_command(cmd("stop_session", SID))
    agent.handle_command(cmd("set_profile", profile="strength_vbt"))
    assert agent.profile.profile == "strength_vbt"


def test_env_telemetry_carries_the_active_session(cfg, tmp_path):
    class Env:
        def read(self):
            return {"temperature_c": 22.5, "pressure_pa": 100000.0}

    link = FakeLink()
    a = Agent(cfg, link, lambda: SimulatedCamera(speed=400), FakeUploader(), env=Env())
    a.env_tick()
    a.session_id = SID
    a.env_tick()
    t = [m for m in link.msgs if "/telemetry/bme280/temperature_c" in m[0]]
    assert [m[1]["session_id"] for m in t] == [None, SID] and t[0][1]["value"] == 22.5
