"""
Device enrichment — runs in the background to enrich unknown devices with:
  1. Vendor name via MAC OUI lookup (macvendors.com API, cached)
  2. HTTP banner (title / Server header) from port 80/443
"""
from __future__ import annotations

import asyncio
import logging
import re

import httpx

from app.models.device import DeviceState, DeviceType
from app.services import device_registry

log = logging.getLogger(__name__)

_vendor_cache: dict[str, str | None] = {}  # mac_prefix → vendor name or None

_ENRICH_INTERVAL = 120   # seconds between full enrichment sweeps
_OUI_REQUEST_DELAY = 1.2  # seconds between macvendors API calls (rate limit)


async def _lookup_vendor(mac: str) -> str | None:
    """Resolve vendor name via macvendors.com for a MAC address (cached)."""
    prefix = mac[:8].lower()  # first 3 octets e.g. "f0:f6:c1"
    if prefix in _vendor_cache:
        return _vendor_cache[prefix]

    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(f"https://api.macvendors.com/{prefix}")
            if r.status_code == 200:
                vendor = r.text.strip()
                _vendor_cache[prefix] = vendor
                return vendor
            # 404 = not found, 429 = rate limited
            _vendor_cache[prefix] = None
    except Exception as e:
        log.debug("OUI lookup failed for %s: %s", prefix, e)
        _vendor_cache[prefix] = None
    return None


async def _get_http_banner(ip: str) -> dict:
    """Try to grab a page title and Server header from port 80."""
    result: dict = {}
    try:
        async with httpx.AsyncClient(timeout=3, follow_redirects=True,
                                     verify=False) as client:
            r = await client.get(f"http://{ip}/")
            if r.status_code < 400:
                server = r.headers.get("server") or r.headers.get("x-powered-by")
                if server:
                    result["http_server"] = server.split(" ")[0][:40]
                m = re.search(r"<title[^>]*>([^<]{1,80})</title>", r.text, re.I)
                if m:
                    result["http_title"] = m.group(1).strip()
    except Exception:
        pass
    return result


async def enrich_device(device: DeviceState) -> None:
    """Enrich a single device in-place (updates registry on discovery)."""
    updates: dict = {}

    # Vendor lookup — any device with a MAC that lacks vendor info
    if device.mac and not device.metadata.get("vendor"):
        vendor = await _lookup_vendor(device.mac)
        if vendor:
            updates["vendor"] = vendor
        await asyncio.sleep(_OUI_REQUEST_DELAY)  # rate-limit API calls

    # HTTP banner — only for UNKNOWN type devices (avoid hammering smart speakers, etc.)
    if device.device_type == DeviceType.UNKNOWN and not device.metadata.get("http_title"):
        banner = await _get_http_banner(device.ip)
        updates.update(banner)

    if updates:
        updated = device.model_copy(update={
            "metadata": {**device.metadata, **updates}
        })
        await device_registry.update(updated)
        log.info("Enriched %s (%s): %s", device.name, device.ip, list(updates.keys()))


async def run_enrichment_loop() -> None:
    """Background task: periodically enrich devices that lack vendor/banner info."""
    await asyncio.sleep(15)  # let discovery settle first
    while True:
        try:
            devices = device_registry.get_all()
            needs_enrich = [
                d for d in devices
                if d.mac and (
                    not d.metadata.get("vendor") or
                    (d.device_type == DeviceType.UNKNOWN and not d.metadata.get("http_title"))
                )
            ]
            if needs_enrich:
                log.info("Enrichment: checking %d devices", len(needs_enrich))
                for device in needs_enrich:
                    await enrich_device(device)
        except Exception:
            log.exception("Enrichment loop error")
        await asyncio.sleep(_ENRICH_INTERVAL)
