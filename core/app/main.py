"""FastAPI application factory."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api import ws
from app.api.auth import TicketStore
from app.api.v1 import router
from app.config import Settings, get_settings
from app.db import make_engine, make_session_factory
from app.events.bus import CommandPublisher, EventBus, LoggingBus, LoggingPublisher
from app.events.live import LiveHub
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
    if not settings.auth_disabled and not settings.api_key:
        raise RuntimeError(
            "API_KEY is not set. Set API_KEY, or AUTH_DISABLED=true for local development only."
        )
    setup_logging(settings.log_json)
    engine = make_engine(settings.database_url)
    factory = make_session_factory(engine)
    registry = ModuleRegistry()
    hub = LiveHub()
    bridge = None
    if settings.mqtt_enabled and publisher is None:
        from app.events.mqtt import MqttBridge

        bridge = publisher = MqttBridge(settings, factory, hub)
    if settings.queue_enabled and bus is None:
        import dramatiq
        from dramatiq.brokers.redis import RedisBroker

        from app.events.queue import DramatiqBus

        broker = RedisBroker(url=settings.redis_url)
        dramatiq.set_broker(broker)
        bus = DramatiqBus(broker, registry)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if create_tables:  # tests / dev only; production uses Alembic
            Base.metadata.create_all(engine)
        registry.load(settings.modules_dir)
        with factory() as db:
            registry.sync_metric_definitions(db)
        if bridge:
            bridge.start()
        yield
        if bridge:
            bridge.stop()

    app = FastAPI(title="Fitness Lab core", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.session_factory = factory
    app.state.registry = registry
    app.state.hub = hub
    app.state.tickets = TicketStore()
    app.state.storage = LocalStorage(settings.storage_dir)
    app.state.bus = bus or LoggingBus()
    app.state.publisher = publisher or LoggingPublisher()
    app.include_router(router)
    app.include_router(ws.router)

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    # Last, so /api, /ws and /healthz win; html=True serves index.html at /.
    if (settings.dashboard_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=settings.dashboard_dir, html=True), name="dashboard")

    return app


def app_factory() -> FastAPI:  # uvicorn --factory app.main:app_factory
    return create_app()
