"""Edge agent (CLAUDE.md §11): heartbeat, commands, profiles, recording, env telemetry."""

from __future__ import annotations

import json
import logging
import signal
import socket
import threading
import time
import uuid
from collections.abc import Callable
from typing import Any, Protocol

import httpx
from fitlab_sdk.events import (
    SCHEMA_VERSION,
    CommandPayload,
    topic_cmd,
    topic_events,
    topic_live,  # noqa: F401  (live tracking publishes here, phase 1)
    topic_status,
    topic_telemetry,
)
from pydantic import ValidationError

from agent import sysinfo
from agent.config import AgentConfig
from agent.drivers.camera import CameraDriver, make_camera
from agent.profiles import Profile, load_profile, valid_profile_name
from agent.recorder import Recorder
from agent.uploader import Uploader

log = logging.getLogger("agent")
ALLOWED_CMDS = {"start_session", "stop_session", "set_profile", "start_capture", "stop_capture"}


class Link(Protocol):
    def publish(self, topic: str, payload: str, qos: int = 0, retain: bool = False) -> None: ...


class EnvSensor(Protocol):
    def read(self) -> dict[str, float]: ...


class Agent:
    def __init__(
        self,
        cfg: AgentConfig,
        link: Link,
        camera_factory: Callable[[], CameraDriver],
        uploader: Uploader,
        env: EnvSensor | None = None,
    ) -> None:
        self.cfg, self.link, self.env = cfg, link, env
        self._lock = threading.RLock()
        self.profile: Profile = load_profile(cfg.profiles_dir, cfg.default_profile)
        self.session_id: str | None = None
        self.recorder = Recorder(camera_factory(), uploader, self._on_recorder_event)

    # -- publishing ----------------------------------------------------------
    def _pub(self, topic: str, body: dict[str, Any], qos: int = 0, retain: bool = False) -> None:
        payload = {"schema": SCHEMA_VERSION, "ts_ns": time.time_ns(), **body}
        self.link.publish(topic, json.dumps(payload), qos, retain)

    def _on_recorder_event(self, name: str, data: dict[str, Any]) -> None:
        self._pub(
            topic_events(self.cfg.station_id),
            {"event": name, "session_id": self.session_id, **data},
            qos=1,
        )

    def publish_status(self, online: bool = True) -> None:
        offset = sysinfo.clock_offset_ms()
        self._pub(
            topic_status(self.cfg.station_id),
            {
                "online": online,
                "profile": self.profile.profile,
                "clock_offset_ms": offset,
                "clock_warning": offset is not None and offset > self.cfg.clock_warn_ms,
                "cpu_temp_c": sysinfo.cpu_temp_c(),
                "throttled": sysinfo.throttled(),
                "recording": self.recorder.recording,
                "session_id": self.session_id,
            },
            qos=1,
            retain=True,
        )

    def env_tick(self) -> None:
        if self.env is None:
            return
        try:
            readings = self.env.read()
        except OSError as exc:
            log.warning("env sensor read failed: %s", exc)
            return
        for channel, value in readings.items():
            self._pub(
                topic_telemetry(self.cfg.station_id, "bme280", channel),
                {"session_id": self.session_id, "value": value},
            )

    # -- commands ------------------------------------------------------------
    def _reject(self, cmd: str, reason: str) -> None:
        log.warning("command %s rejected: %s", cmd, reason)
        self._on_recorder_event("command.rejected", {"cmd": cmd, "reason": reason})

    def handle_command(self, raw: bytes) -> None:
        """Validate and run a command. The broker ACL guarantees only the core can publish here,
        but the payload is still validated: a malformed command must never crash the agent."""
        try:
            msg = CommandPayload.model_validate_json(raw)
        except ValidationError:
            log.warning("ignoring malformed command payload")
            return
        if msg.cmd not in ALLOWED_CMDS:
            self._reject(msg.cmd[:40], "unknown command")
            return
        with self._lock:
            getattr(self, f"_cmd_{msg.cmd}")(msg)

    def _select_profile(self, name: Any) -> bool:
        if not valid_profile_name(name):
            return False
        try:
            self.profile = load_profile(self.cfg.profiles_dir, name)
        except (FileNotFoundError, ValueError, ValidationError):
            return False
        return True

    def _cmd_set_profile(self, msg: CommandPayload) -> None:
        if self.recorder.recording:
            return self._reject("set_profile", "recording in progress")
        if not self._select_profile(msg.args.get("profile")):
            return self._reject("set_profile", "unknown or invalid profile")
        self.publish_status()

    def _cmd_start_session(self, msg: CommandPayload) -> None:
        if self.session_id is not None:
            return self._reject("start_session", "a session is already running")
        try:
            sid = str(uuid.UUID(str(msg.session_id)))
        except ValueError:
            return self._reject("start_session", "invalid session_id")
        wanted = msg.args.get("profile")
        if wanted is not None and not self._select_profile(wanted):
            return self._reject("start_session", "unknown or invalid profile")
        self.session_id = sid
        if msg.args.get("capture", True):
            self._begin_capture()
        self.publish_status()

    def _begin_capture(self) -> None:
        assert self.session_id is not None
        try:
            self.recorder.start(self.session_id, self.profile)
        except (RuntimeError, NotImplementedError, OSError) as exc:
            self._reject("start_capture", str(exc))

    def _cmd_start_capture(self, msg: CommandPayload) -> None:
        if self.session_id is None:
            return self._reject("start_capture", "no active session")
        if self.recorder.recording:
            return self._reject("start_capture", "already recording")
        self._begin_capture()
        self.publish_status()

    def _cmd_stop_capture(self, msg: CommandPayload) -> None:
        self.recorder.stop()
        self.publish_status()

    def _cmd_stop_session(self, msg: CommandPayload) -> None:
        if msg.session_id and msg.session_id != self.session_id:
            return self._reject("stop_session", "session_id does not match the active session")
        self.recorder.stop()
        self.session_id = None
        self.publish_status()

    def shutdown(self) -> None:
        with self._lock:
            self.recorder.stop()
            self.publish_status(online=False)


# -- real MQTT link ------------------------------------------------------------
class PahoLink:  # pragma: no cover - thin wrapper over paho, exercised in the e2e run
    def __init__(self, cfg: AgentConfig) -> None:
        import paho.mqtt.client as mqtt

        self.cfg = cfg
        self.agent: Agent | None = None
        self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"fitlab-{cfg.station_id}")
        self.c.username_pw_set(cfg.mqtt_user, cfg.mqtt_password)
        if cfg.mqtt_tls:
            assert cfg.mqtt_ca_file is not None
            self.c.tls_set(ca_certs=str(cfg.mqtt_ca_file))  # verifies hostname and CA
        will = {"schema": SCHEMA_VERSION, "ts_ns": 0, "online": False}
        self.c.will_set(topic_status(cfg.station_id), json.dumps(will), qos=1, retain=True)
        self.c.on_connect = self._on_connect
        self.c.on_message = self._on_message
        self.c.reconnect_delay_set(1, 30)

    def publish(self, topic: str, payload: str, qos: int = 0, retain: bool = False) -> None:
        self.c.publish(topic, payload, qos=qos, retain=retain)

    def connect(self) -> None:
        self.c.connect_async(self.cfg.mqtt_host, self.cfg.mqtt_port, keepalive=30)
        self.c.loop_start()

    def close(self) -> None:
        self.c.loop_stop()
        self.c.disconnect()

    def _on_connect(self, client, userdata, flags, reason_code, properties=None) -> None:
        log.info("mqtt connected: %s", reason_code)
        client.subscribe(topic_cmd(self.cfg.station_id), qos=1)
        if self.agent:
            self.agent.publish_status()

    def _on_message(self, client, userdata, msg) -> None:
        if self.agent:
            try:
                self.agent.handle_command(msg.payload)
            except Exception:
                log.exception("error handling command")


def register_station(cfg: AgentConfig, profile: str, client: httpx.Client | None = None) -> bool:
    """PUT /stations/{id}; retried with backoff because the server may start later."""
    c = client or httpx.Client(timeout=10.0, verify=cfg.api_verify())
    body = {
        "id": cfg.station_id,
        "name": cfg.station_id,
        "hostname": socket.gethostname(),
        "profile": profile,
    }
    url = f"{cfg.api_url}/api/v1/stations/{cfg.station_id}"
    for attempt in range(6):
        try:
            r = c.put(url, json=body, headers={"X-API-Key": cfg.api_key})
            if r.status_code < 300:
                return True
            if r.status_code < 500:
                log.error("station registration rejected: HTTP %s", r.status_code)
                return False
        except httpx.HTTPError as exc:
            log.warning("registration failed (%s)", exc)
        time.sleep(min(2**attempt, 30))
    return False


def build_env_sensor(cfg: AgentConfig, profile: Profile) -> EnvSensor | None:  # pragma: no cover
    sensor = profile.sensors.env
    if sensor is None:
        return None
    try:
        from smbus2 import SMBus

        from agent.drivers.env_bme280 import Bme280

        return Bme280(SMBus(sensor.bus), sensor.address)
    except (ImportError, OSError) as exc:
        log.warning("no environment sensor (%s): continuing without it", exc)
        return None


def main() -> None:  # pragma: no cover
    logging.basicConfig(
        level=logging.INFO, format='{"ts":"%(asctime)s","lvl":"%(levelname)s","msg":"%(message)s"}'
    )
    cfg = AgentConfig.from_env()
    link = PahoLink(cfg)
    uploader = Uploader(cfg.api_url, cfg.api_key, verify=cfg.api_verify())
    first = load_profile(cfg.profiles_dir, cfg.default_profile)
    agent = Agent(
        cfg,
        link,
        lambda: make_camera(cfg.camera_driver),
        uploader,
        env=build_env_sensor(cfg, first),
    )
    link.agent = agent
    link.connect()
    threading.Thread(target=register_station, args=(cfg, first.profile), daemon=True).start()

    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    period = first.sensors.env.period_s if first.sensors.env else 10.0
    next_env = 0.0
    while not stop.wait(cfg.status_period_s):
        agent.publish_status()
        if time.monotonic() >= next_env:
            agent.env_tick()
            next_env = time.monotonic() + period
    agent.shutdown()
    link.close()


if __name__ == "__main__":
    main()
