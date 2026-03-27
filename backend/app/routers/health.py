from pathlib import Path

from fastapi import APIRouter

from app.services import device_registry

router = APIRouter()

_VERSION_CANDIDATES = [
    Path("/app/VERSION"),
    Path(__file__).parents[3] / "VERSION",  # dev: backend/app/routers/ → project root
]
_VERSION = next(
    (p.read_text().strip() for p in _VERSION_CANDIDATES if p.exists()), "0.0.0"
)


@router.get("/health")
async def health():
    devices = device_registry.get_all()
    online = sum(1 for d in devices if d.online_status.value == "online")
    return {"status": "ok", "version": _VERSION,
            "device_count": len(devices), "online_count": online}


@router.get("/api/version")
async def version():
    return {"version": _VERSION}
