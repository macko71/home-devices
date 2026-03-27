"""
GET    /api/settings         — all app settings as {key: value}
PUT    /api/settings/{key}   — upsert a setting
DELETE /api/settings/{key}   — remove a setting
"""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from app.services import persistence

router = APIRouter(prefix="/api/settings")


class SettingBody(BaseModel):
    value: str


@router.get("")
async def get_settings():
    return await persistence.get_all_settings()


@router.put("/{key}")
async def put_setting(key: str, body: SettingBody):
    await persistence.set_setting(key, body.value)
    return {"key": key, "value": body.value}


@router.delete("/{key}")
async def delete_setting(key: str):
    await persistence.delete_setting(key)
    return {"deleted": key}
