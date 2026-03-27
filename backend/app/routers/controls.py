"""
Device control endpoint — stubs for now; device adapters added incrementally.
"""
from fastapi import APIRouter, HTTPException
from app.models.action import ActionRequest, ActionResponse
from app.models.device import DeviceType
from app.services import device_registry

router = APIRouter(prefix="/api")


@router.post("/devices/{device_id:path}/action", response_model=ActionResponse)
async def send_action(device_id: str, req: ActionRequest):
    device = device_registry.get(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    # Route to the appropriate adapter
    adapter = _get_adapter(device.device_type)
    if not adapter:
        return ActionResponse(
            success=False,
            message=f"No control adapter for device type {device.device_type}",
        )

    try:
        result = await adapter(device, req)
        return result
    except Exception as e:
        return ActionResponse(success=False, message=str(e))


def _get_adapter(device_type: DeviceType):
    from app.services.devices import tasmota
    adapters = {
        DeviceType.TASMOTA: tasmota.handle_action,
    }
    return adapters.get(device_type)
