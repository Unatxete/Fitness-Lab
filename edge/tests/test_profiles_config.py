import pytest
from agent.config import DEFAULT_PROFILES, AgentConfig, ConfigError
from agent.profiles import list_profiles, load_profile
from agent.sysinfo import parse_chrony_offset_ms
from pydantic import ValidationError

EXPECTED = {
    "strength_vbt",
    "strength_vbt_front",
    "jumps",
    "jumps_front",
    "biomech_run",
    "biomech_run_back",
    "biomech_bike",
    "biomech_bike_front",
}


def test_all_eight_section_3_3_profiles_exist_and_validate():
    assert set(list_profiles(DEFAULT_PROFILES)) == EXPECTED
    for name in EXPECTED:
        assert load_profile(DEFAULT_PROFILES, name).profile == name


def test_capture_plan_matches_the_spec():
    vbt = load_profile(DEFAULT_PROFILES, "strength_vbt")
    assert (vbt.camera.width, vbt.camera.height, vbt.camera.fps) == (1280, 720, 120)
    assert vbt.camera.lores is not None and vbt.live is not None  # live tracking only for VBT
    assert vbt.camera.frame_duration_us == 8333  # 120 fps
    bike = load_profile(DEFAULT_PROFILES, "biomech_bike")
    assert (bike.camera.width, bike.camera.height) == (2304, 1296) and bike.camera.fps < 60
    assert load_profile(DEFAULT_PROFILES, "jumps").live is None
    for name in EXPECTED:
        c = load_profile(DEFAULT_PROFILES, name).camera
        assert c.autofocus == "manual" and c.awb == "fixed" and c.shutter_us <= 2000
    assert vbt.camera.calibration_key == "1280x720@lp0.36"


@pytest.mark.parametrize("bad", ["../etc/passwd", "a/b", "Jumps", "", "x" * 80, None, 5])
def test_profile_name_cannot_escape_the_profiles_dir(bad):
    with pytest.raises(ValueError):
        load_profile(DEFAULT_PROFILES, bad)


def test_unknown_profile_and_bad_fps_rejected(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_profile(tmp_path, "nope")
    (tmp_path / "fast.yaml").write_text(
        "profile: fast\ncamera: {width: 1280, height: 720, fps: 240, lens_position: 0.4,"
        " shutter_us: 1500, analogue_gain: 4}\n"
    )
    with pytest.raises(ValidationError):  # the IMX708 cannot exceed 120 fps
        load_profile(tmp_path, "fast")


BASE = {
    "STATION_ID": "pi5",
    "MQTT_PASSWORD": "x",
    "API_KEY": "k",
    "API_URL": "https://lab.example",
    "MQTT_CA_FILE": "/etc/fitlab/ca.crt",
}


def test_config_defaults_to_tls_on_8883():
    c = AgentConfig.from_env(BASE)
    assert c.mqtt_tls and c.mqtt_port == 8883 and c.mqtt_user == "pi5"


@pytest.mark.parametrize(
    "missing", ["STATION_ID", "MQTT_PASSWORD", "API_KEY", "API_URL", "MQTT_CA_FILE"]
)
def test_config_requires_secrets_and_ca(missing):
    env = {k: v for k, v in BASE.items() if k != missing}
    with pytest.raises(ConfigError):
        AgentConfig.from_env(env)


def test_config_rejects_plain_http_api_off_loopback():
    with pytest.raises(ConfigError, match="https"):
        AgentConfig.from_env({**BASE, "API_URL": "http://192.168.1.10:8000"})
    ok = AgentConfig.from_env({**BASE, "API_URL": "http://localhost:8000"})
    assert ok.api_url == "http://localhost:8000"
    opt = AgentConfig.from_env(
        {**BASE, "API_URL": "http://192.168.1.10:8000", "API_ALLOW_INSECURE": "true"}
    )
    assert opt.api_url.startswith("http://")


def test_config_tls_can_be_disabled_explicitly_and_station_id_is_validated():
    env = {k: v for k, v in BASE.items() if k != "MQTT_CA_FILE"}
    c = AgentConfig.from_env({**env, "MQTT_TLS": "false"})
    assert not c.mqtt_tls and c.mqtt_port == 1883 and c.mqtt_ca_file is None
    with pytest.raises(ConfigError):
        AgentConfig.from_env({**BASE, "STATION_ID": "../x"})


def test_parse_chrony_offset():
    csv = "A29FC87B,1.2.3.4,3,1596461236.4,-0.000123456,0.0,0.0,0.0,0.0,0.0,0.0,0.0,Normal"
    assert parse_chrony_offset_ms(csv) == pytest.approx(0.123456)
    assert parse_chrony_offset_ms("garbage") is None


def test_api_trusts_the_lab_ca_only_when_one_is_configured(tmp_path):
    import subprocess

    ca = tmp_path / "ca.crt"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
         "-nodes", "-keyout", str(tmp_path / "k"), "-out", str(ca), "-subj", "/CN=t", "-days", "1"],
        check=True, capture_output=True,
    )  # fmt: skip
    c = AgentConfig.from_env({**BASE, "MQTT_CA_FILE": str(ca)})
    assert c.api_ca_file == ca and c.api_verify() is not True  # defaults to the MQTT CA
    own = AgentConfig.from_env({**BASE, "MQTT_CA_FILE": str(ca), "API_CA_FILE": str(ca)})
    assert own.api_ca_file == ca
    plain = AgentConfig.from_env(
        {k: v for k, v in BASE.items() if k != "MQTT_CA_FILE"} | {"MQTT_TLS": "false"}
    )
    assert plain.api_verify() is True


def test_sensor_mode_is_pinned_for_every_profile():
    for name in EXPECTED:
        c = load_profile(DEFAULT_PROFILES, name).camera
        want = (2304, 1296) if name == "biomech_bike" else (1536, 864)  # §3.2 sensor modes
        assert c.sensor_size == want, name
        assert c.sensor_size[0] >= c.width and c.sensor_size[1] >= c.height


def test_sensor_size_is_optional_and_validated(tmp_path):
    base = (
        "profile: p\ncamera: {width: 1280, height: 720, fps: 120, lens_position: 0.4,"
        " shutter_us: 1500, analogue_gain: 4%s}\n"
    )
    (tmp_path / "p.yaml").write_text(base % "")
    assert load_profile(tmp_path, "p").camera.sensor_size is None
    (tmp_path / "p.yaml").write_text(base % ", sensor_size: [1536]")
    with pytest.raises(ValidationError):
        load_profile(tmp_path, "p")
