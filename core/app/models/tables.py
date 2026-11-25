"""SQLAlchemy models (CLAUDE.md §8). Metrics are generic (metric, value) pairs."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

JsonType = JSON().with_variant(JSONB(), "postgresql")


def _now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


class Athlete(Base):
    __tablename__ = "athletes"
    id: Mapped[uuid.UUID] = _pk()
    alias: Mapped[str] = mapped_column(String(80), unique=True)
    sex: Mapped[str | None] = mapped_column(String(1))
    height_cm: Mapped[float | None] = mapped_column(Float)
    mass_kg: Mapped[float | None] = mapped_column(Float)
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)


class Station(Base):
    __tablename__ = "stations"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    hostname: Mapped[str | None] = mapped_column(String(255))
    profile: Mapped[str | None] = mapped_column(String(64))
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    clock_offset_ms: Mapped[float | None] = mapped_column(Float)


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[uuid.UUID] = _pk()
    station_id: Mapped[str] = mapped_column(ForeignKey("stations.id"))
    kind: Mapped[str] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(120))
    serial: Mapped[str | None] = mapped_column(String(120))
    config: Mapped[dict] = mapped_column(JsonType, default=dict)


class Calibration(Base):
    __tablename__ = "calibrations"
    id: Mapped[uuid.UUID] = _pk()
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"))
    kind: Mapped[str] = mapped_column(String(32))  # intrinsic, scale
    data: Mapped[dict] = mapped_column(JsonType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Session(Base):
    __tablename__ = "sessions"
    id: Mapped[uuid.UUID] = _pk()
    athlete_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("athletes.id"))
    station_id: Mapped[str] = mapped_column(ForeignKey("stations.id"))
    module_id: Mapped[str] = mapped_column(String(64))
    protocol_id: Mapped[str | None] = mapped_column(String(64))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default="created")  # created/running/closed
    env_summary: Mapped[dict] = mapped_column(JsonType, default=dict)
    notes: Mapped[str | None] = mapped_column(Text)


class Trial(Base):
    __tablename__ = "trials"
    id: Mapped[uuid.UUID] = _pk()
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sessions.id"))
    kind: Mapped[str] = mapped_column(String(32))  # set, jump, run_bout, bike_position
    index: Mapped[int] = mapped_column(Integer)
    load_kg: Mapped[float | None] = mapped_column(Float)
    params: Mapped[dict] = mapped_column(JsonType, default=dict)


class Rep(Base):
    __tablename__ = "reps"
    id: Mapped[uuid.UUID] = _pk()
    trial_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trials.id"))
    index: Mapped[int] = mapped_column(Integer)
    t_start_ns: Mapped[int] = mapped_column(BigInteger)
    t_end_ns: Mapped[int] = mapped_column(BigInteger)


class MetricDefinition(Base):
    __tablename__ = "metric_definitions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # "<module>.<metric>"
    module_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(160))
    unit: Mapped[str] = mapped_column(String(32))
    better: Mapped[str] = mapped_column(String(8))
    level: Mapped[str] = mapped_column(String(8))
    description: Mapped[str | None] = mapped_column(Text)


class MetricValue(Base):
    __tablename__ = "metric_values"
    id: Mapped[uuid.UUID] = _pk()
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sessions.id"))
    trial_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("trials.id"))
    rep_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reps.id"))
    metric_id: Mapped[str] = mapped_column(ForeignKey("metric_definitions.id"))
    value: Mapped[float] = mapped_column(Float)
    provisional: Mapped[bool] = mapped_column(Boolean, default=False)
    computed_by: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class MediaAsset(Base):
    __tablename__ = "media_assets"
    id: Mapped[uuid.UUID] = _pk()
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sessions.id"))
    trial_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("trials.id"))
    kind: Mapped[str] = mapped_column(String(32))  # raw_video, annotated_video, fit_file, plot
    uri: Mapped[str] = mapped_column(Text)
    fps_nominal: Mapped[float | None] = mapped_column(Float)
    pts_uri: Mapped[str | None] = mapped_column(Text)
    calibration_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("calibrations.id"))
    sha256: Mapped[str] = mapped_column(String(64))
    meta: Mapped[dict] = mapped_column(JsonType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


# Hypertable in Postgres/Timescale (created in the Alembic migration); no PK on purpose.
timeseries = Table(
    "timeseries",
    Base.metadata,
    Column("time", DateTime(timezone=True), nullable=False),
    Column("session_id", Uuid, nullable=False),
    Column("device_id", String(64), nullable=False),
    Column("channel", String(64), nullable=False),
    Column("value", Float, nullable=False),
)
