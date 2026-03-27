"""
Tasmota/Sonoff adapter — HTTP GET /cm?cmnd= interface.
Works for any device flashed with Tasmota firmware.
"""
from __future__ import annotations

import httpx

from app.models.action import ActionRequest, ActionResponse
from app.models.device import DeviceState


async def get_status(device: DeviceState) -> dict:
    async with httpx.AsyncClient(timeout=3) as client:
        r = await client.get(f"http://{device.ip}/cm", params={"cmnd": "Status 0"})
        r.raise_for_status()
        return r.json()


async def handle_action(device: DeviceState, req: ActionRequest) -> ActionResponse:
    command_map = {
        "power_on": "Power On",
        "power_off": "Power Off",
        "power_toggle": "Power Toggle",
    }
    cmd = command_map.get(req.action)
    if not cmd:
        return ActionResponse(success=False, message=f"Unknown action: {req.action}")

    async with httpx.AsyncClient(timeout=3) as client:
        r = await client.get(f"http://{device.ip}/cm", params={"cmnd": cmd})
        r.raise_for_status()
        data = r.json()
        return ActionResponse(success=True, data=data)
