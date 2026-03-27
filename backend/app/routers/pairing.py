"""
Pairing endpoints for devices requiring out-of-band credential exchange:
  POST /api/pairing/tradfri          — TRADFRI security code
  POST /api/pairing/appletv/start    — initiate Apple TV PIN pairing
  POST /api/pairing/appletv/finish   — submit PIN and store credentials
"""
from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.models.device import DeviceType, OnlineStatus
from app.services import device_registry, persistence, tradfri_gateway, appletv_gateway

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/pairing")


class TradfriPairRequest(BaseModel):
    device_id: str
    security_code: str


@router.post("/tradfri")
async def pair_tradfri(body: TradfriPairRequest):
    if not tradfri_gateway.available():
        raise HTTPException(503, "pytradfri not available in this build")

    device = device_registry.get(body.device_id)
    if not device or device.device_type != DeviceType.TRADFRI_GATEWAY:
        raise HTTPException(404, "TRADFRI gateway not found")

    if device.online_status == OnlineStatus.OFFLINE:
        raise HTTPException(503, "Gateway is offline")

    try:
        psk_id, psk = await asyncio.wait_for(
            tradfri_gateway.pair(device.ip, body.security_code),
            timeout=20,
        )
    except asyncio.TimeoutError:
        raise HTTPException(504, "Gateway did not respond — is it reachable at " + device.ip)
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        log.exception("TRADFRI pairing error")
        raise HTTPException(500, f"Pairing failed: {e}")

    await persistence.set_device_secrets(body.device_id, {"psk_id": psk_id, "psk": psk})

    # Update registry to clear setup_required immediately
    updated = device.model_copy(update={
        "metadata": {
            **device.metadata,
            "setup_required": False,
            "groups": [],
            "group_count": 0,
        }
    })
    await device_registry.update(updated)

    log.info("TRADFRI gateway %s paired successfully (psk_id=%s)", device.ip, psk_id)
    return {"success": True, "message": "Paired successfully — polling will start shortly"}


# ── Apple TV ──────────────────────────────────────────────────────────────────

class AppleTVStartRequest(BaseModel):
    device_id: str
    protocol: str = "MRP"  # MRP (modern) or AirPlay


class AppleTVFinishRequest(BaseModel):
    device_id: str
    session_id: str
    pin: str


@router.post("/appletv/start")
async def start_appletv_pairing(body: AppleTVStartRequest):
    if not appletv_gateway.available():
        raise HTTPException(503, "pyatv not available in this build")

    device = device_registry.get(body.device_id)
    if not device or device.device_type != DeviceType.APPLE_TV:
        raise HTTPException(404, "Apple TV not found")

    if device.online_status == OnlineStatus.OFFLINE:
        raise HTTPException(503, "Apple TV appears offline")

    try:
        session_id = await asyncio.wait_for(
            appletv_gateway.start_pairing(device.ip, body.protocol),
            timeout=15,
        )
    except asyncio.TimeoutError:
        raise HTTPException(504, f"Apple TV did not respond at {device.ip}")
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        log.exception("Apple TV pairing start error")
        raise HTTPException(500, str(e))

    return {
        "session_id": session_id,
        "message": "A PIN is now displayed on your Apple TV. Enter it below.",
    }


@router.post("/appletv/finish")
async def finish_appletv_pairing(body: AppleTVFinishRequest):
    if not appletv_gateway.available():
        raise HTTPException(503, "pyatv not available in this build")

    device = device_registry.get(body.device_id)
    if not device or device.device_type != DeviceType.APPLE_TV:
        raise HTTPException(404, "Apple TV not found")

    try:
        credentials = await asyncio.wait_for(
            appletv_gateway.finish_pairing(body.session_id, body.pin),
            timeout=15,
        )
    except asyncio.TimeoutError:
        raise HTTPException(504, "Timed out waiting for pairing to complete")
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        log.exception("Apple TV pairing finish error")
        raise HTTPException(500, str(e))

    await persistence.set_device_secrets(body.device_id, credentials)

    updated = device.model_copy(update={
        "metadata": {**device.metadata, "setup_required": False}
    })
    await device_registry.update(updated)

    log.info("Apple TV %s paired successfully", device.ip)
    return {"success": True, "message": "Apple TV paired — now playing will update shortly"}
