"""
PATCH /api/devices/{id}     — update name, room
GET  /api/devices/{id}/meta — fetch notes and full persisted meta
GET  /api/network/summary   — health bar data
GET  /api/network/topology  — UniFi infrastructure topology tree
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.config import settings
from app.services import device_registry, persistence

router = APIRouter(prefix="/api")


class DevicePatch(BaseModel):
    name: str | None = None
    room: str | None = None
    notes: str | None = None


@router.patch("/devices/{device_id:path}")
async def patch_device(device_id: str, body: DevicePatch):
    device = device_registry.get(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    # Persist to SQLite
    await persistence.upsert_meta(
        device_id,
        name=body.name,
        room=body.room,
        notes=body.notes,
    )
    # Update in-memory registry (name + room only — notes are drawer-only)
    updated = await device_registry.patch(
        device_id,
        name=body.name,
        room=body.room,
    )
    return updated


@router.get("/devices/{device_id:path}/meta")
async def get_device_meta(device_id: str):
    meta = await persistence.get_meta(device_id)
    if not meta:
        return {"device_id": device_id, "name": None, "room": None, "notes": None}
    return {"device_id": device_id, **meta}


@router.get("/network/topology")
async def network_topology():
    from app.services.pollers import unifi_poller
    if not settings.unifi_configured:
        return {"roots": [], "total_infrastructure": 0, "total_clients": 0,
                "error": "UniFi not configured"}
    return await unifi_poller.get_topology()


@router.get("/network/summary")
async def network_summary():
    from app.services.pollers import unifi_poller
    devices = device_registry.get_all()
    online = sum(1 for d in devices if d.online_status.value == "online")
    offline = sum(1 for d in devices if d.online_status.value == "offline")

    last_scan = unifi_poller.last_scan_at()
    seconds_ago = None
    if last_scan:
        seconds_ago = int((datetime.now(timezone.utc) - last_scan).total_seconds())

    return {
        "online": online,
        "offline": offline,
        "total": len(devices),
        "last_scan_seconds_ago": seconds_ago,
        "unifi_connected": last_scan is not None,
    }
