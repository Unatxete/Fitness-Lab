"""MQTT client: feeds handlers and publishes station commands (QoS 1)."""

from __future__ import annotations

import json
import logging
import time

import paho.mqtt.client as mqtt
from fitlab_sdk.events import SCHEMA_VERSION, topic_cmd
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.events.handlers import SUBSCRIPTIONS, handle_message
from app.events.live import LiveHub

log = logging.getLogger(__name__)


class MqttBridge:
    """Implements CommandPublisher and runs the subscriber loop in a background thread."""

    def __init__(self, settings: Settings, factory: sessionmaker[Session], hub: LiveHub) -> None:
        self._factory, self._hub = factory, hub
        self._c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="fitlab-core")
        if settings.mqtt_user:
            self._c.username_pw_set(settings.mqtt_user, settings.mqtt_password)
        self._c.on_connect = self._on_connect
        self._c.on_message = self._on_message
        self._host, self._port = settings.mqtt_host, settings.mqtt_port

    def start(self) -> None:
        self._c.connect_async(self._host, self._port, keepalive=30)
        self._c.reconnect_delay_set(1, 30)
        self._c.loop_start()

    def stop(self) -> None:
        self._c.loop_stop()
        self._c.disconnect()

    def _on_connect(self, client, userdata, flags, reason_code, properties=None) -> None:
        log.info("mqtt connected: %s", reason_code)
        client.subscribe(SUBSCRIPTIONS)  # re-subscribe on every (re)connect

    def _on_message(self, client, userdata, msg) -> None:
        try:
            handle_message(msg.topic, msg.payload, self._factory, self._hub)
        except Exception:
            log.exception("error handling %s", msg.topic)

    def send(self, station_id: str, cmd: str, session_id: str | None, args: dict) -> None:
        body = {
            "schema": SCHEMA_VERSION,
            "ts_ns": time.time_ns(),
            "session_id": session_id,
            "cmd": cmd,
            "args": args,
        }
        self._c.publish(topic_cmd(station_id), json.dumps(body), qos=1)
