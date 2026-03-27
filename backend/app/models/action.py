from pydantic import BaseModel


class ActionRequest(BaseModel):
    action: str          # e.g. "power_on", "power_off", "play", "pause", "volume"
    params: dict = {}    # action-specific parameters


class ActionResponse(BaseModel):
    success: bool
    message: str = ""
    data: dict = {}
