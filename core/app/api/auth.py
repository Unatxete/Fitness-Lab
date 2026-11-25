"""Shared API-key authentication (fail-closed).

This protects the REST API and the live WebSocket with one key. Per-station
credentials and dashboard users/roles (CLAUDE.md §17) are a later step; until
then every client (edge agent, dashboard) presents the same key.
"""

from __future__ import annotations

import hmac

from fastapi import HTTPException, Request, WebSocket


def _valid(presented: str | None, expected: str) -> bool:
    return presented is not None and hmac.compare_digest(presented.encode(), expected.encode())


def require_api_key(request: Request) -> None:
    settings = request.app.state.settings
    if settings.auth_disabled:
        return
    if not _valid(request.headers.get("x-api-key"), settings.api_key or ""):
        raise HTTPException(401, "missing or invalid API key")


def ws_authorized(ws: WebSocket) -> bool:
    settings = ws.app.state.settings
    if settings.auth_disabled:
        return True
    presented = ws.headers.get("x-api-key") or ws.query_params.get("key")
    return _valid(presented, settings.api_key or "")
