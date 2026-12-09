"""Capture profiles (CLAUDE.md §3.3, §11): one YAML per profile, validated on load."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Lores(_Strict):
    width: int = Field(gt=0)
    height: int = Field(gt=0)


class CameraCfg(_Strict):
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    fps: float = Field(gt=0, le=120)  # 120 fps is the IMX708 maximum
    # Sensor mode to request (None = let picamera2 choose, which may pick a slower mode and
    # silently cap the frame rate). 1536x864 is the 120 fps mode, 2304x1296 the ~56 fps one.
    sensor_size: tuple[int, int] | None = None
    encoder: Literal["libav_h264", "mjpeg", "raw_y"] = "libav_h264"
    encoder_preset: str = "ultrafast"
    denoise: Literal["cdn_off", "cdn_fast", "cdn_hq"] = "cdn_off"
    autofocus: Literal["manual"] = "manual"  # autofocus must stay off while measuring
    lens_position: float = Field(ge=0)  # 1 / distance in metres
    shutter_us: int = Field(gt=0, le=10_000)
    analogue_gain: float = Field(gt=0)
    awb: Literal["fixed"] = "fixed"
    colour_gains: tuple[float, float] = (1.8, 1.5)  # fixed white balance (red, blue)
    lores: Lores | None = None

    @property
    def frame_duration_us(self) -> int:
        return int(round(1e6 / self.fps))

    @property
    def calibration_key(self) -> str:
        """Each mode/resolution + focus pair has its own intrinsic calibration (§3.3)."""
        return f"{self.width}x{self.height}@lp{self.lens_position:g}"


class LiveCfg(_Strict):
    tracker: Literal["bright_circle"]
    roi_px: int = Field(gt=0)
    publish_topic: str


class CaptureCfg(_Strict):
    buffer_dir: Path = Path("/dev/shm/fitlab")
    segment_s: float = Field(default=10.0, gt=0)
    max_buffer_mb: int = Field(default=1024, gt=0)


class EnvSensorCfg(_Strict):
    driver: Literal["bme280"]
    bus: int = 1
    address: int = 0x76
    period_s: float = Field(default=10.0, gt=0)


class SensorsCfg(_Strict):
    env: EnvSensorCfg | None = None


class Profile(_Strict):
    profile: str
    camera: CameraCfg
    live: LiveCfg | None = None
    capture: CaptureCfg = Field(default_factory=CaptureCfg)
    sensors: SensorsCfg = Field(default_factory=SensorsCfg)


def valid_profile_name(name: object) -> bool:
    return isinstance(name, str) and bool(_NAME.match(name))


def load_profile(profiles_dir: Path, name: str) -> Profile:
    """Load profile `name`. The name is validated so it cannot escape profiles_dir."""
    if not valid_profile_name(name):
        raise ValueError(f"invalid profile name {name!r}")
    path = Path(profiles_dir) / f"{name}.yaml"
    if not path.is_file():
        raise FileNotFoundError(f"unknown profile {name!r}")
    prof = Profile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    if prof.profile != name:
        raise ValueError(f"{path.name}: profile field {prof.profile!r} != file name")
    return prof


def list_profiles(profiles_dir: Path) -> list[str]:
    return sorted(p.stem for p in Path(profiles_dir).glob("*.yaml"))
