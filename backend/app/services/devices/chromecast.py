"""
Chromecast action handler — play/pause/stop/volume via pychromecast.
"""
from __future__ import annotations

import logging

from app.models.action import ActionRequest, ActionResponse
from app.models.device import DeviceState
from app.services import chromecast_gateway

log = logging.getLogger(__name__)

VALID_ACTIONS = {"play", "pause", "stop", "quit_app", "volume", "mute", "unmute"}


async def handle_action(device: DeviceState, req: ActionRequest) -> ActionResponse:
    if not chromecast_gateway.available():
        return ActionResponse(success=False, message="pychromecast not installed")

    if req.action not in VALID_ACTIONS:
        return ActionResponse(success=False, message=f"Unknown action: {req.action}")

    try:
        await chromecast_gateway.send_action(device.ip, req.action, req.params)
        return ActionResponse(success=True)
    except TimeoutError:
        return ActionResponse(success=False, message="Chromecast did not respond in time")
    except Exception as e:
        log.warning("Chromecast action error for %s: %s", device.name, e)
        return ActionResponse(success=False, message=str(e))
