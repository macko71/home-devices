import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.routers import controls, devices, health, stream
from app.services.discovery import coordinator

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
)
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("Starting home-devices control center (dev_mode=%s)", settings.dev_mode)
    await coordinator.start(dev_mode=settings.dev_mode)
    yield
    log.info("Shutting down")
    await coordinator.stop()


app = FastAPI(title="Home Devices", lifespan=lifespan)

app.include_router(health.router)
app.include_router(devices.router)
app.include_router(stream.router)
app.include_router(controls.router)

# Serve frontend — check both mounted path (NAS) and dev bind-mount path
_frontend_path = Path("/app/frontend")
if not _frontend_path.exists():
    _frontend_path = Path(__file__).parent.parent.parent / "frontend"

if _frontend_path.exists():
    app.mount("/", StaticFiles(directory=str(_frontend_path), html=True), name="frontend")
    log.info("Serving frontend from %s", _frontend_path)
else:
    log.warning("Frontend directory not found at %s", _frontend_path)
