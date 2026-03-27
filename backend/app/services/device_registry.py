"""
Central in-memory registry of all discovered devices.
Thread-safe via asyncio. Publishes changes to SSE subscribers.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from app.models.device import DeviceState, OnlineStatus

log = logging.getLogger(__name__)

_registry: dict[str, DeviceState] = {}
_subscribers: list[asyncio.Queue] = []
_lock = asyncio.Lock()


async def update(device: DeviceState) -> bool:
    """Update or insert a device. Returns True if state changed."""
    async with _lock:
        existing = _registry.get(device.id)
        changed = existing is None or _has_changed(existing, device)
        if changed:
            _registry[device.id] = device
            log.debug("Registry updated: %s (%s) → %s", device.name, device.id, device.online_status)
            await _publish(device)
        return changed


async def mark_offline(device_id: str) -> None:
    async with _lock:
        device = _registry.get(device_id)
        if device and device.online_status != OnlineStatus.OFFLINE:
            device = device.model_copy(update={"online_status": OnlineStatus.OFFLINE})
            _registry[device_id] = device
            await _publish(device)


def get_all() -> list[DeviceState]:
    return sorted(_registry.values(), key=lambda d: (d.device_type, d.name))


def get(device_id: str) -> DeviceState | None:
    return _registry.get(device_id)


def subscribe() -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue(maxsize=100)
    _subscribers.append(q)
    return q


def unsubscribe(q: asyncio.Queue) -> None:
    try:
        _subscribers.remove(q)
    except ValueError:
        pass


def seed(devices: list[DeviceState]) -> None:
    """Seed known devices synchronously at startup (before event loop issues matter)."""
    for device in devices:
        _registry[device.id] = device


async def _publish(device: DeviceState) -> None:
    dead = []
    for q in _subscribers:
        try:
            q.put_nowait(device)
        except asyncio.QueueFull:
            dead.append(q)
    for q in dead:
        _subscribers.remove(q)


def _has_changed(old: DeviceState, new: DeviceState) -> bool:
    return (
        old.online_status != new.online_status
        or old.ip != new.ip
        or old.hostname != new.hostname
        or old.metadata != new.metadata
    )
