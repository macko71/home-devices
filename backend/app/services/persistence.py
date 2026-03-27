"""
SQLite persistence for user-editable device metadata (name, room, notes)
and encrypted-at-rest device secrets (e.g. TRADFRI PSK).
Database lives at /app/data/devices.db (volume-mounted in production).
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import aiosqlite

log = logging.getLogger(__name__)

_DB_CANDIDATES = [Path("/app/data/devices.db"), Path("data/devices.db")]
_DB_PATH: Path = next((p for p in _DB_CANDIDATES if p.parent.exists()), Path("data/devices.db"))


async def init() -> None:
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(_DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS device_meta (
                device_id  TEXT PRIMARY KEY,
                name       TEXT,
                room       TEXT,
                notes      TEXT,
                updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS device_secrets (
                device_id   TEXT PRIMARY KEY,
                secret_json TEXT NOT NULL,
                updated_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS app_settings (
                key        TEXT PRIMARY KEY,
                value      TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
            )
        """)
        await db.commit()
    log.info("Database initialised at %s", _DB_PATH)


async def get_setting(key: str) -> str | None:
    async with aiosqlite.connect(_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT value FROM app_settings WHERE key = ?", (key,)
        ) as cur:
            row = await cur.fetchone()
            return row["value"] if row else None


async def set_setting(key: str, value: str) -> None:
    async with aiosqlite.connect(_DB_PATH) as db:
        await db.execute("""
            INSERT INTO app_settings (key, value)
            VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value      = excluded.value,
                updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
        """, (key, value))
        await db.commit()


async def delete_setting(key: str) -> None:
    async with aiosqlite.connect(_DB_PATH) as db:
        await db.execute("DELETE FROM app_settings WHERE key = ?", (key,))
        await db.commit()


async def get_all_settings() -> dict[str, str]:
    async with aiosqlite.connect(_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT key, value FROM app_settings") as cur:
            rows = await cur.fetchall()
            return {row["key"]: row["value"] for row in rows}


async def get_meta(device_id: str) -> dict | None:
    async with aiosqlite.connect(_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT name, room, notes, updated_at FROM device_meta WHERE device_id = ?",
            (device_id,)
        ) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None


async def upsert_meta(device_id: str, name: str | None = None,
                      room: str | None = None, notes: str | None = None) -> None:
    async with aiosqlite.connect(_DB_PATH) as db:
        await db.execute("""
            INSERT INTO device_meta (device_id, name, room, notes)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(device_id) DO UPDATE SET
                name       = COALESCE(excluded.name,  name),
                room       = excluded.room,
                notes      = excluded.notes,
                updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
        """, (device_id, name, room, notes))
        await db.commit()


async def get_device_secrets(device_id: str) -> dict | None:
    async with aiosqlite.connect(_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT secret_json FROM device_secrets WHERE device_id = ?", (device_id,)
        ) as cur:
            row = await cur.fetchone()
            return json.loads(row["secret_json"]) if row else None


async def set_device_secrets(device_id: str, secrets: dict) -> None:
    async with aiosqlite.connect(_DB_PATH) as db:
        await db.execute("""
            INSERT INTO device_secrets (device_id, secret_json)
            VALUES (?, ?)
            ON CONFLICT(device_id) DO UPDATE SET
                secret_json = excluded.secret_json,
                updated_at  = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
        """, (device_id, json.dumps(secrets)))
        await db.commit()


async def load_all_secrets() -> dict[str, dict]:
    """Returns {device_id: secrets_dict} for all stored devices."""
    async with aiosqlite.connect(_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT device_id, secret_json FROM device_secrets") as cur:
            rows = await cur.fetchall()
            return {row["device_id"]: json.loads(row["secret_json"]) for row in rows}


async def load_all_meta() -> dict[str, dict]:
    """Returns {device_id: {name, room, notes}} for all stored devices."""
    async with aiosqlite.connect(_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT device_id, name, room, notes FROM device_meta") as cur:
            rows = await cur.fetchall()
            return {row["device_id"]: dict(row) for row in rows}
