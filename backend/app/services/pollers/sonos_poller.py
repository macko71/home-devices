from __future__ import annotations

import asyncio
import logging

from app.config import settings
from app.models.device import DeviceType
from app.models.device import DeviceState
from app.services.pollers.base import PollerBase

log = logging.getLogger(__name__)


class SonosPoller(PollerBase):
    name = "sonos"
    device_types = [DeviceType.SONOS]

    @property
    def interval(self):
        return settings.sonos_poll_interval

    async def poll_one(self, device: DeviceState) -> dict | None:
        try:
            import soco
            sp = soco.SoCo(device.ip)

            transport = await asyncio.to_thread(lambda: sp.get_current_transport_info())
            state = transport.get("current_transport_state", "STOPPED")

            track = {}
            if state in ("PLAYING", "PAUSED_PLAYBACK", "TRANSITIONING"):
                track = await asyncio.to_thread(lambda: sp.get_current_track_info())

            volume = await asyncio.to_thread(lambda: sp.volume)
            mute = await asyncio.to_thread(lambda: sp.mute)

            return {
                "transport_state": state,
                "title": track.get("title", ""),
                "artist": track.get("artist", ""),
                "album": track.get("album", ""),
                "album_art": track.get("album_art_uri", ""),
                "duration": track.get("duration", ""),
                "position": track.get("position", ""),
                "volume": volume,
                "mute": mute,
            }
        except ImportError:
            return {"error": "soco not installed"}
        except Exception as e:
            log.debug("Sonos poll failed for %s: %s", device.ip, e)
            return None


poller = SonosPoller()
