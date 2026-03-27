"""
Apple TV action handler — remote control keys and playback via pyatv.
"""
from __future__ import annotations

import logging

from app.models.action import ActionRequest, ActionResponse
from app.models.device import DeviceState
from app.services import appletv_gateway, persistence

log = logging.getLogger(__name__)


async def handle_action(device: DeviceState, req: ActionRequest) -> ActionResponse:
    if not appletv_gateway.available():
        return ActionResponse(success=False, message="pyatv not installed")

    if device.metadata.get("setup_required", True):
        return ActionResponse(success=False, message="Apple TV not paired yet")

    secrets = await persistence.get_device_secrets(device.id)
    if not secrets:
        return ActionResponse(success=False, message="No credentials — please pair first")

    key = req.action  # action name == key name (play_pause, menu, select, up, ...)
    try:
        await appletv_gateway.send_key(device.ip, secrets, key)
        return ActionResponse(success=True)
    except ValueError as e:
        return ActionResponse(success=False, message=str(e))
    except TimeoutError:
        return ActionResponse(success=False, message="Apple TV did not respond in time")
    except Exception as e:
        log.warning("Apple TV action error for %s: %s", device.name, e)
        return ActionResponse(success=False, message=str(e))
