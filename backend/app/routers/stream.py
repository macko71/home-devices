"""
SSE endpoint — streams device state updates to the frontend.
On connect: sends full snapshot. Then streams each change as it happens.
"""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, Request
from sse_starlette.sse import EventSourceResponse

from app.services import device_registry

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


@router.get("/stream")
async def stream(request: Request):
    async def event_generator():
        # Send full snapshot on connect
        devices = device_registry.get_all()
        yield {
            "event": "snapshot",
            "data": json.dumps([d.model_dump(mode="json") for d in devices]),
        }

        q = device_registry.subscribe()
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    device = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield {
                        "event": "device_update",
                        "data": json.dumps(device.model_dump(mode="json")),
                    }
                except asyncio.TimeoutError:
                    # Keep-alive ping
                    yield {"event": "ping", "data": ""}
        finally:
            device_registry.unsubscribe(q)
            log.debug("SSE client disconnected")

    return EventSourceResponse(event_generator())
