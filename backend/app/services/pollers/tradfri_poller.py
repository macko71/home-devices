"""
TRADFRI poller — polls light groups from the IKEA TRADFRI gateway via CoAP.
Requires pairing first: POST /api/pairing/tradfri with the gateway security code.
"""
from __future__ import annotations

import asyncio
import logging

from app.config import settings
from app.models.device import DeviceType, DeviceState
from app.services import persistence
from app.services.pollers.base import PollerBase
from app.services import tradfri_gateway

log = logging.getLogger(__name__)

POLL_INTERVAL = 60
TIMEOUT = 90


class TradfriPoller(PollerBase):
    name = "tradfri"
    device_types = [DeviceType.TRADFRI_GATEWAY]
    interval = POLL_INTERVAL

    async def poll_one(self, device: DeviceState) -> dict | None:
        if not tradfri_gateway.available():
            return {"setup_required": True, "setup_message": "pytradfri not installed in this build"}

        secrets = await persistence.get_device_secrets(device.id)
        if not secrets or not secrets.get("psk"):
            # Try to auto-pair using stored security code (settings DB first, .env fallback)
            code = (await persistence.get_setting("tradfri_security_code")
                    or settings.tradfri_security_code)
            if not code:
                return {
                    "setup_required": True,
                    "setup_message": "Enter the security code from the label on the back of your TRADFRI gateway",
                }
            log.info("TRADFRI: auto-pairing %s using stored security code", device.name)
            try:
                psk_id, psk = await asyncio.wait_for(
                    tradfri_gateway.pair(device.ip, code), timeout=30
                )
                secrets = {"psk_id": psk_id, "psk": psk}
                await persistence.set_device_secrets(device.id, secrets)
                log.info("TRADFRI: auto-pair succeeded for %s", device.name)
            except Exception as e:
                log.warning("TRADFRI: auto-pair failed for %s: %s", device.name, e)
                return {
                    "setup_required": True,
                    "setup_message": f"Auto-pair failed: {e}",
                }

        try:
            groups = await asyncio.wait_for(
                tradfri_gateway.get_groups(
                    host=device.ip,
                    psk_id=secrets["psk_id"],
                    psk=secrets["psk"],
                ),
                timeout=TIMEOUT,
            )
            return {
                "setup_required": False,
                "groups": groups,
                "group_count": len(groups),
            }
        except asyncio.TimeoutError:
            log.warning("TRADFRI poll timed out for %s (%s)", device.name, device.ip)
            return None
        except Exception as e:
            log.warning("TRADFRI poll error for %s: %s", device.name, e)
            return None


poller = TradfriPoller()
