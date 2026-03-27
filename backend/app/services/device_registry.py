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


async def patch(device_id: str, name: str | None = None,
                room: str | None = None) -> DeviceState | None:
    """Apply user-editable fields to an existing device and publish the change."""
    async with _lock:
        device = _registry.get(device_id)
        if not device:
            return None
        updates = {}
        if name is not None:
            updates["name"] = name
        if room is not None:
            updates["room"] = room or None   # empty string → None
        updated = device.model_copy(update=updates)
        _registry[device_id] = updated
        await _publish(updated)
        return updated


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
    for device in devices:
        _registry[device.id] = device


def apply_db_meta(meta_map: dict[str, dict]) -> None:
    """Overlay persisted name/room from DB onto seeded devices."""
    for device_id, meta in meta_map.items():
        device = _registry.get(device_id)
        if device:
            updates = {}
            if meta.get("name"):
                updates["name"] = meta["name"]
            if meta.get("room"):
                updates["room"] = meta["room"]
            if updates:
                _registry[device_id] = device.model_copy(update=updates)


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
        or old.name != new.name
        or old.room != new.room
        or old.metadata != new.metadata
    )
