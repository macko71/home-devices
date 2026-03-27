"""
Apple TV poller — polls now-playing status when credentials are stored.
Requires pairing first via POST /api/pairing/appletv/start.
"""
from __future__ import annotations

import logging

from app.models.device import DeviceType, DeviceState
from app.services.pollers.base import PollerBase
from app.services import appletv_gateway, persistence

log = logging.getLogger(__name__)


class AppleTVPoller(PollerBase):
    name = "appletv"
    device_types = [DeviceType.APPLE_TV]
    interval = 10

    async def poll_one(self, device: DeviceState) -> dict | None:
        if not appletv_gateway.available():
            return {"setup_required": True,
                    "setup_message": "pyatv not available in this build"}

        secrets = await persistence.get_device_secrets(device.id)
        if not secrets:
            return {
                "setup_required": True,
                "setup_message": "Pair this Apple TV via the Setup button in the device drawer",
            }

        try:
            status = await appletv_gateway.get_status(device.ip, secrets)
            return {"setup_required": False, **status}
        except Exception as e:
            log.debug("Apple TV poll failed for %s (%s): %s", device.name, device.ip, e)
            return None


poller = AppleTVPoller()
