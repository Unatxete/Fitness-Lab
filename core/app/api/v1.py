"""REST API v1 (CLAUDE.md §9.4)."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fitlab_sdk.events import LabEvent
from fitlab_sdk.timing import analyse_pts
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from app import schemas
from app.api.auth import require_api_key
from app.api.deps import get_bus, get_db, get_publisher, get_registry, get_storage
from app.events.bus import CommandPublisher, EventBus
from app.models import Athlete, MediaAsset, Session, Station, Trial, timeseries
from app.modules.registry import ModuleRegistry
from app.services.playback import PlaybackError, ensure_mp4
from app.services.storage import Storage, UploadTooLarge

router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_api_key)])
Db = Annotated[DbSession, Depends(get_db)]
MEDIA_KINDS = {"raw_video", "annotated_video", "fit_file", "plot"}


def _now() -> datetime:
    return datetime.now(UTC)


def _env_summary(db: DbSession, session_id: uuid.UUID) -> dict:
    """Mean/min/max of every telemetry channel recorded during the session."""
    rows = db.execute(
        select(
            timeseries.c.channel,
            func.avg(timeseries.c.value),
            func.min(timeseries.c.value),
            func.max(timeseries.c.value),
            func.count(),
        )
        .where(timeseries.c.session_id == session_id)
        .group_by(timeseries.c.channel)
    ).all()
    return {
        ch: {"mean": round(avg, 3), "min": lo, "max": hi, "n": n} for ch, avg, lo, hi, n in rows
    }


# --- athletes -------------------------------------------------------------
@router.post("/athletes", response_model=schemas.AthleteOut, status_code=201)
def create_athlete(body: schemas.AthleteIn, db: Db):
    a = Athlete(**body.model_dump())
    db.add(a)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "alias already exists") from None
    return a


@router.get("/athletes", response_model=list[schemas.AthleteOut])
def list_athletes(db: Db):
    return db.scalars(select(Athlete).order_by(Athlete.alias)).all()


@router.get("/athletes/{athlete_id}", response_model=schemas.AthleteOut)
def get_athlete(athlete_id: uuid.UUID, db: Db):
    a = db.get(Athlete, athlete_id)
    if not a:
        raise HTTPException(404, "athlete not found")
    return a


# --- stations -------------------------------------------------------------
@router.put("/stations/{station_id}", response_model=schemas.StationOut)
def register_station(station_id: str, body: schemas.StationIn, db: Db):
    """Idempotent registration used by the edge agent at startup."""
    if body.id != station_id:
        raise HTTPException(422, "id in path and body differ")
    s = db.get(Station, station_id) or Station(id=station_id)
    s.name, s.hostname, s.profile = body.name, body.hostname, body.profile
    s.last_seen = _now()
    db.add(s)
    db.commit()
    return s


@router.get("/stations", response_model=list[schemas.StationOut])
def list_stations(db: Db):
    return db.scalars(select(Station).order_by(Station.id)).all()


# --- modules --------------------------------------------------------------
@router.get("/modules")
def list_modules(registry: Annotated[ModuleRegistry, Depends(get_registry)]):
    return [m.model_dump(mode="json") for m in registry.all()]


# --- sessions -------------------------------------------------------------
@router.post("/sessions", response_model=schemas.SessionOut, status_code=201)
def create_session(
    body: schemas.SessionIn, db: Db, registry: Annotated[ModuleRegistry, Depends(get_registry)]
):
    if registry.get(body.module_id) is None:
        raise HTTPException(422, f"unknown module {body.module_id!r}")
    if body.protocol_id and not registry.has_protocol(body.module_id, body.protocol_id):
        raise HTTPException(422, f"unknown protocol {body.protocol_id!r} for {body.module_id}")
    if not db.get(Athlete, body.athlete_id):
        raise HTTPException(404, "athlete not found")
    if not db.get(Station, body.station_id):
        raise HTTPException(404, "station not found")
    s = Session(**body.model_dump())
    db.add(s)
    db.commit()
    return s


@router.get("/sessions", response_model=list[schemas.SessionOut])
def list_sessions(db: Db, athlete_id: uuid.UUID | None = None):
    q = select(Session).order_by(Session.started_at.desc().nulls_last())
    if athlete_id:
        q = q.where(Session.athlete_id == athlete_id)
    return db.scalars(q).all()


def _session_or_404(db: DbSession, session_id: uuid.UUID) -> Session:
    s = db.get(Session, session_id)
    if not s:
        raise HTTPException(404, "session not found")
    return s


@router.get("/sessions/{session_id}", response_model=schemas.SessionOut)
def get_session(session_id: uuid.UUID, db: Db):
    return _session_or_404(db, session_id)


@router.post("/sessions/{session_id}/ws-ticket")
def ws_ticket(session_id: uuid.UUID, request: Request, db: Db):
    """Single-use ticket (30 s) to open /ws/live/{session_id} without the API key in the URL."""
    s = _session_or_404(db, session_id)
    return {"ticket": request.app.state.tickets.issue(str(s.id)), "expires_in": 30}


@router.post("/sessions/{session_id}/start", response_model=schemas.SessionOut)
def start_session(
    session_id: uuid.UUID,
    db: Db,
    bus: Annotated[EventBus, Depends(get_bus)],
    pub: Annotated[CommandPublisher, Depends(get_publisher)],
    registry: Annotated[ModuleRegistry, Depends(get_registry)],
):
    s = _session_or_404(db, session_id)
    if s.status != "created":
        raise HTTPException(409, f"session is {s.status}")
    s.status, s.started_at = "running", _now()
    db.commit()
    pub.send(
        s.station_id,
        "start_session",
        str(s.id),
        {
            "module_id": s.module_id,
            "protocol_id": s.protocol_id,
            "profile": registry.get(s.module_id).edge_profile,  # type: ignore[union-attr]
        },
    )
    bus.emit(LabEvent(name="session.started", ts_ns=time.time_ns(), session_id=str(s.id)))
    return s


@router.post("/sessions/{session_id}/stop", response_model=schemas.SessionOut)
def stop_session(
    session_id: uuid.UUID,
    db: Db,
    bus: Annotated[EventBus, Depends(get_bus)],
    pub: Annotated[CommandPublisher, Depends(get_publisher)],
):
    s = _session_or_404(db, session_id)
    if s.status != "running":
        raise HTTPException(409, f"session is {s.status}")
    s.status, s.ended_at = "closed", _now()
    s.env_summary = _env_summary(db, s.id)
    db.commit()
    pub.send(s.station_id, "stop_session", str(s.id), {})
    bus.emit(LabEvent(name="session.closed", ts_ns=time.time_ns(), session_id=str(s.id)))
    return s


# --- media ----------------------------------------------------------------
@router.post("/media", response_model=schemas.MediaOut, status_code=201)
def upload_media(
    request: Request,
    db: Db,
    storage: Annotated[Storage, Depends(get_storage)],
    bus: Annotated[EventBus, Depends(get_bus)],
    session_id: Annotated[uuid.UUID, Form()],
    kind: Annotated[str, Form()],
    file: Annotated[UploadFile, File()],
    pts: Annotated[UploadFile | None, File()] = None,
    trial_id: Annotated[uuid.UUID | None, Form()] = None,
    fps_nominal: Annotated[float | None, Form()] = None,
    segment_index: Annotated[int | None, Form()] = None,
    camera_settings: Annotated[str | None, Form()] = None,
):
    if kind not in MEDIA_KINDS:
        raise HTTPException(422, f"kind must be one of {sorted(MEDIA_KINDS)}")
    s = _session_or_404(db, session_id)
    if trial_id is not None:
        trial = db.get(Trial, trial_id)
        if trial is None or trial.session_id != s.id:
            raise HTTPException(422, "trial_id does not belong to this session")
    max_bytes = request.app.state.settings.max_upload_mb * 1024 * 1024
    asset_id = uuid.uuid4()
    base = f"{s.id}/{asset_id}"
    suffix = "".join(c for c in (file.filename or "").rsplit(".", 1)[-1:] if c.isalnum()) or "bin"
    try:
        uri, sha = storage.save(f"{base}/media.{suffix}", file.file, max_bytes=max_bytes)
        pts_uri = storage.save(f"{base}/pts.txt", pts.file, max_bytes=max_bytes)[0] if pts else None
    except UploadTooLarge:
        storage.delete_prefix(base)
        raise HTTPException(413, f"upload exceeds {max_bytes // (1024 * 1024)} MB") from None
    meta = {
        "segment_index": segment_index,
        "station_id": s.station_id,  # taken from the session, never from the client
        "camera_settings": camera_settings,
        "filename": file.filename,
    }
    asset = MediaAsset(
        id=asset_id,
        session_id=s.id,
        trial_id=trial_id,
        kind=kind,
        uri=uri,
        fps_nominal=fps_nominal,
        pts_uri=pts_uri,
        sha256=sha,
        meta=meta,
    )
    db.add(asset)
    db.commit()
    bus.emit(
        LabEvent(
            name="clip.uploaded",
            ts_ns=time.time_ns(),
            session_id=str(s.id),
            data={"media_id": str(asset.id), "kind": kind},
        )
    )
    return asset


@router.get("/media", response_model=list[schemas.MediaOut])
def list_media(db: Db, session_id: uuid.UUID):
    return db.scalars(
        select(MediaAsset)
        .where(MediaAsset.session_id == session_id)
        .order_by(MediaAsset.created_at)
    ).all()


def _asset_or_404(db: DbSession, media_id: uuid.UUID) -> MediaAsset:
    a = db.get(MediaAsset, media_id)
    if not a:
        raise HTTPException(404, "media not found")
    return a


@router.get("/media/{media_id}", response_model=schemas.MediaOut)
def get_media(media_id: uuid.UUID, db: Db):
    return _asset_or_404(db, media_id)


@router.get("/media/{media_id}/playback")
def media_playback(media_id: uuid.UUID, db: Db, storage: Annotated[Storage, Depends(get_storage)]):
    """MP4 of the segment for the browser <video> (supports Range requests)."""
    asset = _asset_or_404(db, media_id)
    try:
        path = ensure_mp4(storage, asset)
    except PlaybackError as exc:
        raise HTTPException(exc.status, str(exc)) from None
    return FileResponse(path, media_type="video/mp4")


def _read_pts_ns(storage: Storage, uri: str) -> list[int]:
    with storage.open(uri) as f:
        text = f.read().decode("ascii", errors="ignore")
    return [round(float(ln) * 1e6) for ln in text.splitlines() if ln[:1].isdigit()]


def _pts_report(pts: list[int]) -> dict:
    if len(pts) < 3:
        return {"frames": len(pts), "error": "too few frames to analyse"}
    try:
        r = analyse_pts(pts)
    except ValueError as exc:
        return {"frames": len(pts), "error": str(exc)}
    return {
        "frames": r.frames,
        "real_fps": round(r.real_fps, 2),
        "missing_frames": r.missing_frames,
        "dropped_pct": round(r.dropped_pct, 3),
        "max_gap_ms": round(r.max_gap_ns / 1e6, 2),
    }


@router.get("/media/{media_id}/pts-report")
def media_pts_report(
    media_id: uuid.UUID, db: Db, storage: Annotated[Storage, Depends(get_storage)]
):
    asset = _asset_or_404(db, media_id)
    if not asset.pts_uri:
        raise HTTPException(404, "this media has no pts file")
    return _pts_report(_read_pts_ns(storage, asset.pts_uri))


@router.get("/sessions/{session_id}/pts-report")
def session_pts_report(
    session_id: uuid.UUID, db: Db, storage: Annotated[Storage, Depends(get_storage)]
):
    """Dropped frames over the whole take: segments are joined by pts, so gaps *between*
    segments count too (CLAUDE.md §3.2, phase 0 'done when': < 1 % dropped)."""
    _session_or_404(db, session_id)
    assets = db.scalars(
        select(MediaAsset)
        .where(MediaAsset.session_id == session_id, MediaAsset.kind == "raw_video")
        .where(MediaAsset.pts_uri.is_not(None))
    ).all()
    assets = sorted(assets, key=lambda a: (a.meta or {}).get("segment_index") or 0)
    pts: list[int] = []
    for a in assets:
        pts.extend(_read_pts_ns(storage, a.pts_uri))
    return {"segments": len(assets), **_pts_report(pts)}
