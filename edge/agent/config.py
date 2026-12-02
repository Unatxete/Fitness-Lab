"""Agent configuration from environment variables (never from argv; no secrets in the repo)."""

from __future__ import annotations

import os
import re
import ssl
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

_STATION_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
DEFAULT_PROFILES = Path(__file__).parent / "profiles"


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class AgentConfig:
    station_id: str
    mqtt_host: str
    mqtt_port: int
    mqtt_user: str
    mqtt_password: str
    mqtt_tls: bool
    mqtt_ca_file: Path | None
    api_url: str
    api_key: str
    api_ca_file: Path | None = None  # lab CA for HTTPS to the API; None = system CAs
    profiles_dir: Path = DEFAULT_PROFILES
    default_profile: str = "jumps"
    camera_driver: str = "pi"  # "pi" (picamera2) or "sim" (development without hardware)
    status_period_s: float = 5.0
    clock_warn_ms: float = 5.0

    def api_verify(self) -> ssl.SSLContext | bool:
        """TLS verification for httpx: trust the lab CA when one is configured."""
        return (
            ssl.create_default_context(cafile=str(self.api_ca_file)) if self.api_ca_file else True
        )

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> AgentConfig:
        e = os.environ if env is None else env

        def need(name: str) -> str:
            v = e.get(name, "").strip()
            if not v:
                raise ConfigError(f"{name} is required")
            return v

        station = need("STATION_ID")
        if not _STATION_RE.match(station):
            raise ConfigError("STATION_ID must match [A-Za-z0-9_-]{1,64}")
        tls = e.get("MQTT_TLS", "true").strip().lower() not in ("false", "0", "no")
        ca_file = Path(need("MQTT_CA_FILE")) if tls else None  # broker certificate is verified
        api_url = need("API_URL").rstrip("/")
        host = urlparse(api_url).hostname or ""
        loopback = host in ("localhost", "127.0.0.1", "::1")
        insecure_ok = e.get("API_ALLOW_INSECURE", "false").strip().lower() in ("true", "1", "yes")
        if not api_url.startswith("https://") and not loopback and not insecure_ok:
            raise ConfigError(
                "API_URL must be https:// (the API key is sent in a header); "
                "set API_ALLOW_INSECURE=true only on a trusted isolated network"
            )
        driver = e.get("CAMERA_DRIVER", "pi")
        if driver not in ("pi", "sim"):
            raise ConfigError("CAMERA_DRIVER must be 'pi' or 'sim'")
        return cls(
            station_id=station,
            mqtt_host=e.get("MQTT_HOST", "localhost"),
            mqtt_port=int(e.get("MQTT_PORT", "8883" if tls else "1883")),
            mqtt_user=e.get("MQTT_USER", station),  # broker ACL: username == station id
            mqtt_password=need("MQTT_PASSWORD"),
            mqtt_tls=tls,
            mqtt_ca_file=ca_file,
            api_url=api_url,
            api_key=need("API_KEY"),
            api_ca_file=Path(ca) if (ca := e.get("API_CA_FILE", "").strip()) else ca_file,
            profiles_dir=Path(e.get("PROFILES_DIR", str(DEFAULT_PROFILES))),
            default_profile=e.get("DEFAULT_PROFILE", "jumps"),
            camera_driver=driver,
            status_period_s=float(e.get("STATUS_PERIOD_S", "5")),
            clock_warn_ms=float(e.get("CLOCK_WARN_MS", "5")),
        )
