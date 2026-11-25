from __future__ import annotations

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session

from app.events.bus import CommandPublisher, EventBus
from app.modules.registry import ModuleRegistry
from app.services.storage import Storage


def get_db(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as s:
        yield s


def get_registry(request: Request) -> ModuleRegistry:
    return request.app.state.registry


def get_storage(request: Request) -> Storage:
    return request.app.state.storage


def get_bus(request: Request) -> EventBus:
    return request.app.state.bus


def get_publisher(request: Request) -> CommandPublisher:
    return request.app.state.publisher
