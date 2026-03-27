from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel


class DeviceType(str, Enum):
    SONOS = "SONOS"
    TRADFRI_GATEWAY = "TRADFRI_GATEWAY"
    CHROMECAST = "CHROMECAST"
    APPLE_TV = "APPLE_TV"
    TASMOTA = "TASMOTA"
    CAMERA = "CAMERA"
    ROUTER = "ROUTER"
    NAS = "NAS"
    COMPUTER = "COMPUTER"
    PHONE = "PHONE"
    UNKNOWN = "UNKNOWN"


class OnlineStatus(str, Enum):
    ONLINE = "online"
    OFFLINE = "offline"
    UNKNOWN = "unknown"


class DeviceState(BaseModel):
    # MAC address (normalized lowercase, colon-separated) is the canonical ID.
    # Devices with no known MAC use IP as id with prefix "ip:"
    id: str
    ip: str
    mac: str | None = None
    name: str
    hostname: str | None = None
    device_type: DeviceType = DeviceType.UNKNOWN
    online_status: OnlineStatus = OnlineStatus.UNKNOWN
    last_seen: datetime | None = None
    # Device-specific data: e.g. Sonos track, Tasmota power state
    metadata: dict = {}

    @staticmethod
    def normalize_mac(mac: str) -> str:
        return mac.lower().replace("-", ":").strip()

    @staticmethod
    def make_id(mac: str | None, ip: str) -> str:
        if mac:
            return DeviceState.normalize_mac(mac)
        return f"ip:{ip}"
