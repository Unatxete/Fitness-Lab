from pathlib import Path

import pytest
from agent.config import DEFAULT_PROFILES, AgentConfig
from agent.profiles import load_profile


@pytest.fixture
def cfg(tmp_path):
    return AgentConfig(
        station_id="pi5",
        mqtt_host="localhost",
        mqtt_port=8883,
        mqtt_user="pi5",
        mqtt_password="x",
        mqtt_tls=False,
        mqtt_ca_file=None,
        api_url="http://localhost:8000",
        api_key="k",
        profiles_dir=DEFAULT_PROFILES,
        default_profile="jumps",
        camera_driver="sim",
    )


@pytest.fixture
def profile(tmp_path: Path):
    """The jumps profile with a tiny segment length and a temp buffer dir."""
    p = load_profile(DEFAULT_PROFILES, "jumps")
    cap = p.capture.model_copy(update={"buffer_dir": tmp_path / "buf", "segment_s": 1.0})
    return p.model_copy(update={"capture": cap})
