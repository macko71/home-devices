"""
mDNS/Zeroconf discovery — listens for smart home service advertisements.
Maps well-known service types to DeviceType.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Callable

from zeroconf import ServiceStateChange
from zeroconf.asyncio import AsyncServiceBrowser, AsyncZeroconf

from app.models.device import DeviceType

log = logging.getLogger(__name__)

# Map mDNS service type → DeviceType
SERVICE_TYPE_MAP: dict[str, DeviceType] = {
    "_sonos._tcp.local.": DeviceType.SONOS,
    "_googlecast._tcp.local.": DeviceType.CHROMECAST,
    "_hap._tcp.local.": DeviceType.TRADFRI_GATEWAY,  # TRADFRI advertises HomeKit
    "_appletv._tcp.local.": DeviceType.APPLE_TV,
    "_mediaremotetv._tcp.local.": DeviceType.APPLE_TV,
    "_companion-link._tcp.local.": DeviceType.APPLE_TV,
    "_tasmota._tcp.local.": DeviceType.TASMOTA,
    "_coap._udp.local.": DeviceType.TRADFRI_GATEWAY,
    "_miio._udp.local.": DeviceType.CAMERA,
}


class MdnsDiscovery:
    def __init__(self, on_device: Callable[[dict], None]):
        self._on_device = on_device
        self._zc: AsyncZeroconf | None = None
        self._browser: AsyncServiceBrowser | None = None

    async def start(self) -> None:
        self._zc = AsyncZeroconf()
        services = list(SERVICE_TYPE_MAP.keys())
        self._browser = AsyncServiceBrowser(
            self._zc.zeroconf,
            services,
            handlers=[self._handle_change],
        )
        log.info("mDNS discovery started, watching %d service types", len(services))

    async def stop(self) -> None:
        if self._zc:
            await self._zc.async_close()

    def _handle_change(
        self,
        zeroconf,
        service_type: str,
        name: str,
        state_change: ServiceStateChange,
    ) -> None:
        if state_change not in (ServiceStateChange.Added, ServiceStateChange.Updated):
            return
        # Schedule async resolution without blocking the zeroconf thread
        asyncio.get_event_loop().call_soon_threadsafe(
            lambda: asyncio.ensure_future(self._resolve(zeroconf, service_type, name))
        )

    async def _resolve(self, zeroconf, service_type: str, name: str) -> None:
        from zeroconf.asyncio import AsyncServiceInfo
        info = AsyncServiceInfo(service_type, name)
        try:
            await asyncio.wait_for(info.async_request(zeroconf, 3000), timeout=5)
        except Exception:
            return

        addresses = info.parsed_addresses()
        if not addresses:
            return

        ip = addresses[0]
        device_type = SERVICE_TYPE_MAP.get(service_type, DeviceType.UNKNOWN)
        friendly_name = info.get_name()

        self._on_device({
            "ip": ip,
            "name": friendly_name,
            "device_type": device_type,
            "hostname": info.server,
            "metadata": {"service_type": service_type},
        })
        log.debug("mDNS found: %s @ %s (%s)", friendly_name, ip, device_type)
