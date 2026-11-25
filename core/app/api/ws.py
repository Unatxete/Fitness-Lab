from __future__ import annotations

import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.api.auth import ws_authorized

router = APIRouter()


@router.websocket("/ws/live/{session_id}")
async def live(ws: WebSocket, session_id: str):
    if not ws_authorized(ws, session_id):
        await ws.close(code=1008)
        return
    hub = ws.app.state.hub
    hub.bind_loop(asyncio.get_running_loop())
    await ws.accept()
    q = hub.subscribe(session_id)
    try:
        while True:
            await ws.send_json(await q.get())
    except WebSocketDisconnect:
        pass
    finally:
        hub.unsubscribe(session_id, q)
