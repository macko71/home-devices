import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.routers import controls, devices, health, stream, meta, pairing
from app.routers import settings as settings_router
from app.services import device_registry, persistence
from app.services.discovery import coordinator, enrichment
from app.services.pollers import (
    sonos_poller, tasmota_poller, tradfri_poller,
    appletv_poller, unifi_poller, chromecast_poller
)

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
)
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("Starting home-devices control center (dev_mode=%s)", settings.dev_mode)

    # 1. Initialise SQLite
    await persistence.init()

    # 2. Start device discovery (seeds known hosts + starts ARP/mDNS/ping loops)
    await coordinator.start(dev_mode=settings.dev_mode)

    # 3. Apply persisted names/rooms from DB on top of seeded devices
    db_meta = await persistence.load_all_meta()
    device_registry.apply_db_meta(db_meta)
    log.info("Applied DB metadata for %d devices", len(db_meta))

    # 4. Start status pollers
    for poller in [sonos_poller.poller, tasmota_poller.poller,
                   tradfri_poller.poller, appletv_poller.poller,
                   unifi_poller.poller, chromecast_poller.poller]:
        await poller.start()

    # 5. Start background enrichment (vendor lookup, HTTP banner)
    asyncio.ensure_future(enrichment.run_enrichment_loop())

    yield

    log.info("Shutting down")
    await coordinator.stop()


app = FastAPI(title="Home Devices", lifespan=lifespan)

app.include_router(health.router)
app.include_router(devices.router)
app.include_router(stream.router)
app.include_router(controls.router)
app.include_router(meta.router)
app.include_router(pairing.router)
app.include_router(settings_router.router)

_frontend_path = Path("/app/frontend")
if not _frontend_path.exists():
    _frontend_path = Path(__file__).parent.parent.parent / "frontend"

if _frontend_path.exists():
    app.mount("/", StaticFiles(directory=str(_frontend_path), html=True), name="frontend")
    log.info("Serving frontend from %s", _frontend_path)
else:
    log.warning("Frontend directory not found at %s", _frontend_path)
