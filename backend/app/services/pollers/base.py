from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from app.models.device import DeviceState, DeviceType, OnlineStatus
from app.services import device_registry

log = logging.getLogger(__name__)


class PollerBase:
    interval: int = 30
    device_types: list[DeviceType] = []
    name: str = "unnamed"

    async def start(self) -> None:
        asyncio.ensure_future(self._loop())
        log.info("Poller started: %s (every %ds)", self.name, self.interval)

    async def _loop(self) -> None:
        # Stagger startup slightly to avoid hammering devices simultaneously
        await asyncio.sleep(5)
        while True:
            devices = [d for d in device_registry.get_all()
                       if d.device_type in self.device_types
                       and d.online_status != OnlineStatus.OFFLINE]
            if devices:
                await asyncio.gather(*[self._poll_one(d) for d in devices],
                                     return_exceptions=True)
            await asyncio.sleep(self.interval)

    async def _poll_one(self, device: DeviceState) -> None:
        try:
            metadata = await self.poll_one(device)
            if metadata is not None:
                updated = device.model_copy(update={
                    "metadata": {**device.metadata, **metadata},
                    "online_status": OnlineStatus.ONLINE,
                    "last_seen": datetime.now(timezone.utc),
                })
                await device_registry.update(updated)
        except Exception as e:
            log.debug("Poller %s failed for %s (%s): %s", self.name, device.name, device.ip, e)

    async def poll_one(self, device: DeviceState) -> dict | None:
        """Override in subclass. Return dict to merge into metadata, or None to skip."""
        return None
