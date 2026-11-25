"""Module manifest schema (CLAUDE.md §7.1)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Better = Literal["higher", "lower", "none"]
Level = Literal["rep", "trial", "session"]
EventName = Literal[
    "session.started",
    "session.closed",
    "clip.uploaded",
    "trial.closed",
    "fit.imported",
    "calibration.updated",
]
_ID = r"^[a-z][a-z0-9_]*$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Requires(_Strict):
    sensors: list[str] = Field(default_factory=list)
    gpu: bool = False


class Protocol(_Strict):
    id: str = Field(pattern=_ID)
    name: str
    exercises: list[str] = Field(default_factory=list)


class MetricDef(_Strict):
    id: str = Field(pattern=_ID)
    name: str
    unit: str
    better: Better
    level: Level
    description: str = ""


class Manifest(_Strict):
    id: str = Field(pattern=_ID)
    name: str
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    requires: Requires = Field(default_factory=Requires)
    edge_profile: str | None = None
    subscribes: list[EventName] = Field(default_factory=list)
    protocols: list[Protocol] = Field(default_factory=list)
    metrics: list[MetricDef] = Field(default_factory=list)
    panels: list[str] = Field(default_factory=list)

    @field_validator("version", mode="before")
    @classmethod
    def _version_as_str(cls, v: object) -> object:
        return str(v) if not isinstance(v, str) else v

    @model_validator(mode="after")
    def _unique_ids(self) -> Manifest:
        for label, items in (("metric", self.metrics), ("protocol", self.protocols)):
            ids = [i.id for i in items]
            dup = {i for i in ids if ids.count(i) > 1}
            if dup:
                raise ValueError(f"duplicate {label} ids: {sorted(dup)}")
        return self

    @property
    def computed_by(self) -> str:
        return f"{self.id}@{self.version}"


def load_manifest(path: str | Path) -> Manifest:
    """Load and validate a manifest.yaml."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return Manifest.model_validate(data)
