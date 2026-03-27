"""
Sonos action handler — play/pause/next/volume via soco.
"""
from __future__ import annotations

import asyncio
import logging

from app.models.action import ActionRequest, ActionResponse
from app.models.device import DeviceState

log = logging.getLogger(__name__)


async def handle_action(device: DeviceState, req: ActionRequest) -> ActionResponse:
    try:
        import soco
    except ImportError:
        return ActionResponse(success=False, message="soco not installed")

    try:
        sp = soco.SoCo(device.ip)

        match req.action:
            case "play":
                await asyncio.to_thread(sp.play)
            case "pause":
                await asyncio.to_thread(sp.pause)
            case "next":
                await asyncio.to_thread(sp.next)
            case "previous":
                await asyncio.to_thread(sp.previous)
            case "volume":
                level = max(0, min(100, int(req.params.get("level", 50))))
                await asyncio.to_thread(lambda: setattr(sp, "volume", level))
            case "mute":
                await asyncio.to_thread(lambda: setattr(sp, "mute", True))
            case "unmute":
                await asyncio.to_thread(lambda: setattr(sp, "mute", False))
            case _:
                return ActionResponse(success=False, message=f"Unknown action: {req.action}")

        return ActionResponse(success=True)
    except Exception as e:
        log.warning("Sonos action %s failed for %s: %s", req.action, device.ip, e)
        return ActionResponse(success=False, message=str(e))
