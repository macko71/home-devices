"""
Chromecast poller — polls now-playing status and volume every 20s.
"""
from __future__ import annotations

import logging

from app.models.device import DeviceType, DeviceState
from app.services.pollers.base import PollerBase
from app.services import chromecast_gateway

log = logging.getLogger(__name__)


class ChromecastPoller(PollerBase):
    name = "chromecast"
    device_types = [DeviceType.CHROMECAST]
    interval = 20

    async def poll_one(self, device: DeviceState) -> dict | None:
        if not chromecast_gateway.available():
            return None
        try:
            return await chromecast_gateway.get_status(device.ip)
        except Exception as e:
            log.debug("Chromecast poll failed for %s (%s): %s", device.name, device.ip, e)
            return None


poller = ChromecastPoller()
