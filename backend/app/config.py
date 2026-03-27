import json
import os
from pathlib import Path
from pydantic_settings import BaseSettings

# Walk up from this file to find the .env at project root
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

    # Raw JSON string; mapped from KNOWN_DEVICES env var
    known_devices: str = "[]"

    model_config = {"env_file": str(_ENV_FILE), "extra": "ignore",
                    "populate_by_name": True}

    def get_known_devices(self) -> list[dict]:
        raw = os.environ.get("KNOWN_DEVICES", self.known_devices)
        try:
            return json.loads(raw)
        except Exception:
            return []


settings = Settings()
