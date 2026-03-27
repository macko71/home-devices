"""
Discovery coordinator — orchestrates ARP, mDNS and ping sweep.
Merges results into the device registry. Runs as background asyncio tasks.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from app.config import settings
from app.models.device import DeviceState, DeviceType, OnlineStatus
from app.services import device_registry
from app.services.discovery import arp, ping_sweep
from app.services.discovery.mdns import MdnsDiscovery

log = logging.getLogger(__name__)

# MAC OUI prefix → DeviceType (fallback identification when mDNS is unavailable)
OUI_MAP: dict[str, tuple[DeviceType, str]] = {
    "f0:f6:c1": (DeviceType.SONOS, "Sonos"),
    "70:74:14": (DeviceType.TRADFRI_GATEWAY, "IKEA TRADFRI"),
    "c8:69:cd": (DeviceType.APPLE_TV, "Apple TV"),
    "00:11:32": (DeviceType.NAS, "Synology NAS"),
    "78:45:58": (DeviceType.ROUTER, "Ubiquiti"),
    "3c:dc:75": (DeviceType.TASMOTA, "Espressif"),
    "c0:84:7d": (DeviceType.CHROMECAST, "Harman/JBL"),
    "a4:40:3d": (DeviceType.CAMERA, "Mi Camera"),
    "0c:51:01": (DeviceType.UNKNOWN, "Apple Airport"),
    "c0:95:6d": (DeviceType.COMPUTER, "Mac"),
    "60:cf:84": (DeviceType.COMPUTER, "ASUS"),
    "c0:47:0e": (DeviceType.COMPUTER, "Dell"),
}


def _infer_from_mac(mac: str) -> tuple[DeviceType, str | None]:
    prefix = ":".join(mac.lower().split(":")[:3])
    match = OUI_MAP.get(prefix)
    if match:
        return match
    return DeviceType.UNKNOWN, None


def _make_device(ip: str, mac: str | None, name: str | None, hostname: str | None,
                 device_type: DeviceType | None = None, metadata: dict | None = None) -> DeviceState:
    if not device_type or device_type == DeviceType.UNKNOWN:
        if mac:
            inferred_type, inferred_name = _infer_from_mac(mac)
            device_type = inferred_type
            if not name:
                name = inferred_name

    return DeviceState(
        id=DeviceState.make_id(mac, ip),
        ip=ip,
        mac=mac,
        name=name or hostname or ip,
        hostname=hostname,
        device_type=device_type or DeviceType.UNKNOWN,
        online_status=OnlineStatus.ONLINE,
        last_seen=datetime.now(timezone.utc),
        metadata=metadata or {},
    )


async def run_arp_loop() -> None:
    """Continuously refresh ARP table and update registry."""
    while True:
        try:
            entries = await arp.read_arp_table()
            for entry in entries:
                existing = device_registry.get(DeviceState.make_id(entry.get("mac"), entry["ip"]))
                # Preserve name/type from existing or known-hosts; ARP just confirms online
                if existing:
                    updated = existing.model_copy(update={
                        "ip": entry["ip"],
                        "online_status": OnlineStatus.ONLINE,
                        "last_seen": datetime.now(timezone.utc),
                        "hostname": entry.get("hostname") or existing.hostname,
                    })
                    await device_registry.update(updated)
                else:
                    device = _make_device(
                        ip=entry["ip"],
                        mac=entry.get("mac"),
                        name=None,
                        hostname=entry.get("hostname"),
                    )
                    await device_registry.update(device)
        except Exception:
            log.exception("ARP loop error")
        await asyncio.sleep(settings.discovery_interval_seconds)


async def run_ping_sweep_loop(cidr: str) -> None:
    """Periodically ping-sweep subnet; newly alive IPs trigger ARP refresh."""
    await asyncio.sleep(10)  # let ARP run first
    while True:
        try:
            alive = await ping_sweep.sweep(cidr)
            log.info("Ping sweep: %d hosts alive", len(alive))
            # After sweep the ARP table is populated; ARP loop will pick up new entries
        except Exception:
            log.exception("Ping sweep error")
        await asyncio.sleep(settings.ping_sweep_interval_seconds)


def _on_mdns_device(info: dict) -> None:
    """Called from mDNS thread when a service is discovered."""
    asyncio.get_event_loop().call_soon_threadsafe(
        lambda: asyncio.ensure_future(_handle_mdns_device(info))
    )


async def _handle_mdns_device(info: dict) -> None:
    ip = info.get("ip")
    if not ip:
        return
    existing = None
    # Try to find by IP if we don't have MAC yet
    for d in device_registry.get_all():
        if d.ip == ip:
            existing = d
            break

    if existing:
        updated = existing.model_copy(update={
            "online_status": OnlineStatus.ONLINE,
            "last_seen": datetime.now(timezone.utc),
            "device_type": info.get("device_type", existing.device_type),
            "hostname": info.get("hostname") or existing.hostname,
            "metadata": {**existing.metadata, **info.get("metadata", {})},
        })
        await device_registry.update(updated)
    else:
        device = _make_device(
            ip=ip,
            mac=None,
            name=info.get("name"),
            hostname=info.get("hostname"),
            device_type=info.get("device_type"),
            metadata=info.get("metadata"),
        )
        await device_registry.update(device)


_mdns: MdnsDiscovery | None = None


async def start(dev_mode: bool = False) -> None:
    global _mdns

    # Seed known devices first so they appear immediately
    _seed_known_devices()

    if dev_mode:
        log.info("Dev mode: skipping ARP and mDNS (using known hosts only)")
        asyncio.ensure_future(_dev_ping_loop())
        return

    # Start mDNS listener
    _mdns = MdnsDiscovery(on_device=_on_mdns_device)
    await _mdns.start()

    # Start background loops
    asyncio.ensure_future(run_arp_loop())
    asyncio.ensure_future(run_ping_sweep_loop(settings.network_cidr))
    log.info("Discovery coordinator started (network: %s)", settings.network_cidr)


async def stop() -> None:
    if _mdns:
        await _mdns.stop()


def _seed_known_devices() -> None:
    devices = []
    for entry in settings.get_known_devices():
        try:
            d = DeviceState(
                id=DeviceState.make_id(entry.get("mac"), entry["ip"]),
                ip=entry["ip"],
                mac=entry.get("mac"),
                name=entry.get("name", entry["ip"]),
                device_type=DeviceType(entry.get("type", "UNKNOWN")),
                online_status=OnlineStatus.UNKNOWN,
            )
            devices.append(d)
        except Exception as e:
            log.warning("Bad known device entry %s: %s", entry, e)
    device_registry.seed(devices)
    log.info("Seeded %d known devices", len(devices))


async def _dev_ping_loop() -> None:
    """In dev mode: just ping known hosts every 30s to check online status."""
    while True:
        for device in device_registry.get_all():
            online = await _ping_once(device.ip)
            updated = device.model_copy(update={
                "online_status": OnlineStatus.ONLINE if online else OnlineStatus.OFFLINE,
                "last_seen": datetime.now(timezone.utc) if online else device.last_seen,
            })
            await device_registry.update(updated)
        await asyncio.sleep(settings.discovery_interval_seconds)


async def _ping_once(ip: str) -> bool:
    try:
        proc = await asyncio.create_subprocess_exec(
            "ping", "-c", "1", "-W", "1", ip,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await asyncio.wait_for(proc.wait(), timeout=3)
        return proc.returncode == 0
    except Exception:
        return False
