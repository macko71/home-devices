from fastapi import APIRouter
from app.services import device_registry

router = APIRouter()


@router.get("/health")
async def health():
    devices = device_registry.get_all()
    online = sum(1 for d in devices if d.online_status.value == "online")
    return {"status": "ok", "device_count": len(devices), "online_count": online}
