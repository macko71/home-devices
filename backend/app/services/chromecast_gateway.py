"""
Chromecast gateway — wraps pychromecast for status polling and control.
All pychromecast calls are synchronous and run in a thread pool.
"""
from __future__ import annotations

import asyncio
import logging

log = logging.getLogger(__name__)

try:
    import pychromecast
    _CC_AVAILABLE = True
except ImportError:
    _CC_AVAILABLE = False
    log.warning("pychromecast not installed — Chromecast integration disabled")

TIMEOUT = 10
PORT = 8009


def available() -> bool:
    return _CC_AVAILABLE


def _connect(ip: str):
    cc = pychromecast.Chromecast(host=ip, port=PORT)
    cc.wait(timeout=TIMEOUT)
    return cc


def _get_status_sync(ip: str) -> dict:
    cc = _connect(ip)
    try:
        mc = cc.media_controller
        mc.update_status()

        cs = cc.status
        ms = mc.status

        return {
            "app": cc.app_display_name or "",
            "volume": round((cs.volume_level if cs else 0.5) * 100),
            "muted": bool(cs.volume_muted) if cs else False,
            "state": ms.player_state if ms else "IDLE",
            "title": ms.title if ms else None,
            "artist": ms.artist if ms else None,
            "album": ms.album_name if ms else None,
        }
    finally:
        cc.disconnect()


def _action_sync(ip: str, action: str, params: dict) -> None:
    cc = _connect(ip)
    try:
        mc = cc.media_controller
        if action == "play":
            mc.play()
        elif action == "pause":
            mc.pause()
        elif action == "stop":
            mc.stop()
        elif action == "quit_app":
            cc.quit_app()
        elif action == "volume":
            level = max(0, min(100, int(params.get("level", 50))))
            cc.set_volume(level / 100)
        elif action == "mute":
            cc.set_volume_muted(True)
        elif action == "unmute":
            cc.set_volume_muted(False)
    finally:
        cc.disconnect()


async def get_status(ip: str) -> dict:
    return await asyncio.wait_for(
        asyncio.to_thread(_get_status_sync, ip),
        timeout=TIMEOUT + 2,
    )


async def send_action(ip: str, action: str, params: dict) -> None:
    await asyncio.wait_for(
        asyncio.to_thread(_action_sync, ip, action, params),
        timeout=TIMEOUT + 2,
    )
