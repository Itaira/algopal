"""WebSocket hub: pushes a status payload to every connected dashboard every few seconds."""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import WebSocket, WebSocketDisconnect

log = logging.getLogger("ws")


class Hub:
    def __init__(self):
        self.clients: set[WebSocket] = set()
        self._task: asyncio.Task | None = None

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.clients.add(ws)

    def disconnect(self, ws: WebSocket):
        self.clients.discard(ws)

    async def broadcast(self, payload: dict):
        dead = []
        data = json.dumps(payload, default=str)
        for ws in list(self.clients):
            try:
                await ws.send_text(data)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

    def start(self, make_payload, interval: float = 3.0):
        async def loop():
            while True:
                try:
                    if self.clients:
                        await self.broadcast(make_payload())
                except Exception as e:  # noqa: BLE001
                    log.debug("ws broadcast failed: %s", e)
                await asyncio.sleep(interval)

        self._task = asyncio.create_task(loop(), name="ws-hub")

    async def stop(self):
        if self._task:
            self._task.cancel()


async def serve(ws: WebSocket, hub: Hub, make_payload):
    await hub.connect(ws)
    try:
        await ws.send_text(json.dumps(make_payload(), default=str))
        while True:
            await ws.receive_text()  # keepalive / ignore client messages
    except WebSocketDisconnect:
        pass
    finally:
        hub.disconnect(ws)
