"""Shared API-key authentication (fail-closed).

This protects the REST API and the live WebSocket with one key. Per-station
credentials and dashboard users/roles (CLAUDE.md §17) are a later step; until
then every client (edge agent, dashboard) presents the same key.
"""

from __future__ import annotations

import hmac
import secrets
import time

from fastapi import HTTPException, Request, WebSocket


def _valid(presented: str | None, expected: str) -> bool:
    return presented is not None and hmac.compare_digest(presented.encode(), expected.encode())


def require_api_key(request: Request) -> None:
    settings = request.app.state.settings
    if settings.auth_disabled:
        return
    if not _valid(request.headers.get("x-api-key"), settings.api_key or ""):
        raise HTTPException(401, "missing or invalid API key")


class TicketStore:
    """Short-lived, single-use WebSocket tickets bound to one session.

    The long-lived API key never goes in a URL (it would end up in access logs and
    browser history): an authenticated REST call mints a ticket, and the WebSocket
    URL carries only that ticket.
    """

    TTL_S = 30.0

    def __init__(self) -> None:
        self._t: dict[str, tuple[str, float]] = {}

    def issue(self, session_id: str) -> str:
        now = time.monotonic()
        self._t = {k: v for k, v in self._t.items() if v[1] > now}  # drop expired
        ticket = secrets.token_urlsafe(24)
        self._t[ticket] = (session_id, now + self.TTL_S)
        return ticket

    def consume(self, ticket: str | None, session_id: str) -> bool:
        if not ticket:
            return False
        entry = self._t.pop(ticket, None)  # single use, even if it fails below
        return entry is not None and entry[0] == session_id and entry[1] > time.monotonic()


def ws_authorized(ws: WebSocket, session_id: str) -> bool:
    settings = ws.app.state.settings
    if settings.auth_disabled:
        return True
    if _valid(ws.headers.get("x-api-key"), settings.api_key or ""):  # non-browser clients
        return True
    return ws.app.state.tickets.consume(ws.query_params.get("ticket"), session_id)
