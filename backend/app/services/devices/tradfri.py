"""
TRADFRI action handler — controls light groups via CoAP.
"""
from __future__ import annotations

import asyncio
import logging

from app.models.action import ActionRequest, ActionResponse
from app.models.device import DeviceState
from app.services import persistence, tradfri_gateway

log = logging.getLogger(__name__)
TIMEOUT = 10


async def handle_action(device: DeviceState, req: ActionRequest) -> ActionResponse:
    if device.metadata.get("setup_required"):
        return ActionResponse(success=False, message="TRADFRI gateway not paired yet")

    secrets = await persistence.get_device_secrets(device.id)
    if not secrets or not secrets.get("psk"):
        return ActionResponse(success=False, message="No pairing credentials found — please pair first")

    host = device.ip
    psk_id = secrets["psk_id"]
    psk = secrets["psk"]
    params = req.params
    action = req.action

    try:
        if action in ("group_on", "group_off"):
            group_id = int(params["group_id"])
            await asyncio.wait_for(
                tradfri_gateway.set_group_state(host, psk_id, psk, group_id, action == "group_on"),
                timeout=TIMEOUT,
            )
            return ActionResponse(success=True, message=f"Group {'on' if action == 'group_on' else 'off'}")

        if action == "group_dim":
            group_id = int(params["group_id"])
            dimmer = int(params.get("dimmer", 200))
            await asyncio.wait_for(
                tradfri_gateway.set_group_dimmer(host, psk_id, psk, group_id, dimmer),
                timeout=TIMEOUT,
            )
            return ActionResponse(success=True, message=f"Dimmer set to {dimmer}")

        if action == "group_color_temp":
            group_id = int(params["group_id"])
            mireds = int(params.get("mireds", 370))
            await asyncio.wait_for(
                tradfri_gateway.set_group_color_temp(host, psk_id, psk, group_id, mireds),
                timeout=TIMEOUT,
            )
            kelvin = round(1_000_000 / mireds)
            return ActionResponse(success=True, message=f"Color temp set to {kelvin}K")

        return ActionResponse(success=False, message=f"Unknown action: {action}")

    except asyncio.TimeoutError:
        return ActionResponse(success=False, message="Gateway did not respond in time")
    except KeyError as e:
        return ActionResponse(success=False, message=f"Missing parameter: {e}")
    except Exception as e:
        log.warning("TRADFRI action error: %s", e)
        return ActionResponse(success=False, message=str(e))
