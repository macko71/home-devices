from fastapi import APIRouter, HTTPException
from app.services import device_registry

router = APIRouter(prefix="/api")


@router.get("/devices")
async def list_devices():
    return device_registry.get_all()


@router.get("/devices/{device_id:path}")
async def get_device(device_id: str):
    device = device_registry.get(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
    return device
