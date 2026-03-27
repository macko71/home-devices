import json
import os
from pathlib import Path
from pydantic_settings import BaseSettings

_HERE = Path(__file__).resolve()
_ENV_FILE = next(
    (p / ".env" for p in [_HERE.parent, _HERE.parent.parent, _HERE.parent.parent.parent]
     if (p / ".env").exists()),
    ".env",
)


class Settings(BaseSettings):
    host: str = "0.0.0.0"
    port: int = 8080
    log_level: str = "info"
    dev_mode: bool = False

    network_cidr: str = "192.168.2.0/24"
    discovery_interval_seconds: int = 30
    ping_sweep_interval_seconds: int = 60

    known_devices: str = "[]"

    # UniFi
    unifi_host: str = "192.168.2.1"
    unifi_port: int = 443
    unifi_api_key: str = ""
    # Legacy username/password auth (not needed when api_key is set)
    unifi_user: str = ""
    unifi_pass: str = ""

    # TRADFRI — optional fallback security code (app settings take priority)
    tradfri_security_code: str = ""

    # Sonos poll interval (seconds)
    sonos_poll_interval: int = 15
    # Tasmota poll interval
    tasmota_poll_interval: int = 30
    # UniFi poll interval
    unifi_poll_interval: int = 30

    model_config = {"env_file": str(_ENV_FILE), "extra": "ignore",
                    "populate_by_name": True}

    def get_known_devices(self) -> list[dict]:
        raw = os.environ.get("KNOWN_DEVICES", self.known_devices)
        try:
            return json.loads(raw)
        except Exception:
            return []

    @property
    def unifi_configured(self) -> bool:
        return bool(self.unifi_api_key or (self.unifi_user and self.unifi_pass))


settings = Settings()
