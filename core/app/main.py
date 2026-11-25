"""FastAPI application factory."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1 import router
from app.config import Settings, get_settings
from app.db import make_engine, make_session_factory
from app.events.bus import CommandPublisher, EventBus, LoggingBus, LoggingPublisher
from app.logging import setup_logging
from app.models import Base
from app.modules.registry import ModuleRegistry
from app.services.storage import LocalStorage


def create_app(
    settings: Settings | None = None,
    *,
    bus: EventBus | None = None,
    publisher: CommandPublisher | None = None,
    create_tables: bool = False,
) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.log_json)
    engine = make_engine(settings.database_url)
    factory = make_session_factory(engine)
    registry = ModuleRegistry()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if create_tables:  # tests / dev only; production uses Alembic
            Base.metadata.create_all(engine)
        registry.load(settings.modules_dir)
        with factory() as db:
            registry.sync_metric_definitions(db)
        yield

    app = FastAPI(title="Fitness Lab core", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.session_factory = factory
    app.state.registry = registry
    app.state.storage = LocalStorage(settings.storage_dir)
    app.state.bus = bus or LoggingBus()
    app.state.publisher = publisher or LoggingPublisher()
    app.include_router(router)

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    return app


def app_factory() -> FastAPI:  # uvicorn --factory app.main:app_factory
    return create_app()
