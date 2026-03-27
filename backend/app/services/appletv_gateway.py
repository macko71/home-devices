"""
Apple TV gateway — wraps pyatv for status polling, pairing, and control.
pyatv is natively async.

Pairing flow (two HTTP calls):
  1. POST /api/pairing/appletv/start → session_id (Apple TV shows PIN)
  2. POST /api/pairing/appletv/finish {session_id, pin} → credentials stored
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone

log = logging.getLogger(__name__)

try:
    import pyatv
    import pyatv.const
    _PYATV_AVAILABLE = True
except ImportError:
    _PYATV_AVAILABLE = False
    log.warning("pyatv not installed — Apple TV integration disabled")

SCAN_TIMEOUT = 8
CONNECT_TIMEOUT = 10

# In-memory pairing sessions: {session_id: {"pairing": obj, "config": obj, "expires": datetime}}
_pairing_sessions: dict = {}


def available() -> bool:
    return _PYATV_AVAILABLE


async def scan(ip: str):
    """Scan for Apple TV at given IP. Returns config or None."""
    if not _PYATV_AVAILABLE:
        return None
    results = await asyncio.wait_for(
        pyatv.scan(hosts=[ip], timeout=SCAN_TIMEOUT),
        timeout=SCAN_TIMEOUT + 2,
    )
    return results[0] if results else None


def _apply_credentials(config, credentials: dict) -> None:
    """Apply stored credentials dict {protocol_name: creds_string} to a config."""
    for proto_name, creds in credentials.items():
        try:
            protocol = getattr(pyatv.const.Protocol, proto_name)
            config.set_credentials(protocol, creds)
        except Exception:
            pass


async def get_status(ip: str, credentials: dict) -> dict:
    if not _PYATV_AVAILABLE:
        return {}

    config = await scan(ip)
    if not config:
        raise RuntimeError(f"Apple TV not found at {ip}")

    _apply_credentials(config, credentials)

    atv = await asyncio.wait_for(pyatv.connect(config), timeout=CONNECT_TIMEOUT)
    try:
        playing = await atv.metadata.playing()
        state = playing.device_state
        return {
            "state": state.name.upper() if state else "IDLE",
            "title": playing.title,
            "artist": playing.artist,
            "album": playing.album,
            "position": playing.position,
            "total_time": playing.total_time,
            "app": getattr(playing, "app", None),
        }
    finally:
        atv.close()


async def send_key(ip: str, credentials: dict, key: str) -> None:
    if not _PYATV_AVAILABLE:
        raise RuntimeError("pyatv not installed")

    config = await scan(ip)
    if not config:
        raise RuntimeError(f"Apple TV not found at {ip}")

    _apply_credentials(config, credentials)

    atv = await asyncio.wait_for(pyatv.connect(config), timeout=CONNECT_TIMEOUT)
    try:
        rc = atv.remote_control
        key_map = {
            "play_pause": rc.play_pause,
            "play":       rc.play,
            "pause":      rc.pause,
            "stop":       rc.stop,
            "next":       rc.next,
            "previous":   rc.previous,
            "menu":       rc.menu,
            "home":       rc.home,
            "select":     rc.select,
            "up":         rc.up,
            "down":       rc.down,
            "left":       rc.left,
            "right":      rc.right,
            "volume_up":  rc.volume_up,
            "volume_down": rc.volume_down,
        }
        fn = key_map.get(key)
        if fn is None:
            raise ValueError(f"Unknown key: {key}")
        await fn()
    finally:
        atv.close()


# ── Pairing ────────────────────────────────────────────────────────────────────

async def start_pairing(ip: str, protocol_name: str = "MRP") -> str:
    """Begin pairing. Returns session_id. Apple TV will show a PIN."""
    if not _PYATV_AVAILABLE:
        raise RuntimeError("pyatv not installed")

    config = await scan(ip)
    if not config:
        raise RuntimeError(f"Apple TV not found at {ip}")

    protocol = getattr(pyatv.const.Protocol, protocol_name, pyatv.const.Protocol.MRP)
    pairing = await pyatv.pair(config, protocol)
    await pairing.begin()

    session_id = str(uuid.uuid4())
    _pairing_sessions[session_id] = {
        "pairing": pairing,
        "config": config,
        "protocol": protocol_name,
        "ip": ip,
        "expires": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    # Clean up stale sessions
    _cleanup_sessions()
    return session_id


async def finish_pairing(session_id: str, pin: str) -> dict:
    """Submit PIN and complete pairing. Returns {protocol_name: credentials_string}."""
    session = _pairing_sessions.pop(session_id, None)
    if not session:
        raise RuntimeError("Pairing session not found or expired")

    pairing = session["pairing"]
    try:
        pairing.pin(int(pin))
        await pairing.finish()

        if not pairing.has_paired:
            raise RuntimeError("Pairing failed — wrong PIN?")

        creds = pairing.service.credentials
        await pairing.close()
        return {session["protocol"]: str(creds)}
    except Exception:
        await pairing.close()
        raise


def _cleanup_sessions() -> None:
    now = datetime.now(timezone.utc)
    expired = [k for k, v in _pairing_sessions.items() if v["expires"] < now]
    for k in expired:
        del _pairing_sessions[k]
