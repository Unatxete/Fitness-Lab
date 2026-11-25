"""Pydantic schemas (API I/O)."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class AthleteIn(BaseModel):
    alias: str = Field(min_length=1, max_length=80)
    sex: str | None = Field(default=None, pattern="^[MFX]$")
    height_cm: float | None = Field(default=None, gt=0, lt=260)
    mass_kg: float | None = Field(default=None, gt=0, lt=400)
    consent_at: datetime | None = None
    notes: str | None = None


class AthleteOut(_Out, AthleteIn):
    id: uuid.UUID


class StationIn(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    name: str
    hostname: str | None = None
    profile: str | None = None


class StationOut(_Out, StationIn):
    last_seen: datetime | None = None
    clock_offset_ms: float | None = None


class SessionIn(BaseModel):
    athlete_id: uuid.UUID
    station_id: str
    module_id: str
    protocol_id: str | None = None
    notes: str | None = None


class SessionOut(_Out):
    id: uuid.UUID
    athlete_id: uuid.UUID
    station_id: str
    module_id: str
    protocol_id: str | None
    started_at: datetime | None
    ended_at: datetime | None
    status: str
    env_summary: dict
    notes: str | None


class MediaOut(_Out):
    id: uuid.UUID
    session_id: uuid.UUID
    trial_id: uuid.UUID | None
    kind: str
    uri: str
    fps_nominal: float | None
    pts_uri: str | None
    sha256: str
    meta: dict
    created_at: datetime
