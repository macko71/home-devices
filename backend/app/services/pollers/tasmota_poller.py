from __future__ import annotations

import logging

import httpx

from app.config import settings
from app.models.device import DeviceType, DeviceState
from app.services.pollers.base import PollerBase

log = logging.getLogger(__name__)


class TasmotaPoller(PollerBase):
    name = "tasmota"
    device_types = [DeviceType.TASMOTA]

    @property
    def interval(self):
        return settings.tasmota_poll_interval

    async def poll_one(self, device: DeviceState) -> dict | None:
        try:
            async with httpx.AsyncClient(timeout=3) as client:
                r = await client.get(f"http://{device.ip}/cm", params={"cmnd": "Status 0"})
                r.raise_for_status()
                data = r.json()

            sts = data.get("StatusSTS", {})
            status = data.get("Status", {})
            fwr = data.get("StatusFWR", {})
            wifi = sts.get("Wifi", {})

            # Power can be int (0/1) or string ("ON"/"OFF")
            raw_power = status.get("Power", sts.get("POWER", 0))
            if isinstance(raw_power, str):
                power_on = raw_power.upper() == "ON"
            else:
                power_on = bool(raw_power)

            return {
                "power": power_on,
                "rssi": wifi.get("RSSI", 0),
                "uptime": sts.get("Uptime", ""),
                "firmware": fwr.get("Version", ""),
            }
        except Exception as e:
            log.debug("Tasmota poll failed for %s: %s", device.ip, e)
            return None


poller = TasmotaPoller()
