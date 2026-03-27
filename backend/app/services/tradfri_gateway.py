"""
TRADFRI gateway — direct CoAP calls via coap-client-openssl subprocess.
Bypasses pytradfri to avoid libcoap3 output-format incompatibilities.

TRADFRI CoAP API (all on port 5684, DTLS):
  Pairing:  POST /15011/9063  auth=Client_identity:<security_code>
  Groups:   GET  /15004       auth=<psk_id>:<psk>
  Devices:  GET  /15001/{id}  — individual device capabilities
  Control:  PUT  /15004/{id}  payload={"5850":1} or {"5851":200} or {"5711":370}
            PUT  /15001/{id}  payload={"3311":[{"5711":370}]}
"""
from __future__ import annotations

import asyncio
import json
import logging
import shutil
import subprocess
import uuid

log = logging.getLogger(__name__)

_COAP_BIN: str | None = None

for _candidate in ("coap-client-gnutls", "coap-client-openssl", "coap-client"):
    if shutil.which(_candidate):
        _COAP_BIN = _candidate
        log.info("TRADFRI: using CoAP binary: %s", _COAP_BIN)
        break

if not _COAP_BIN:
    log.warning("TRADFRI: no coap-client binary found — TRADFRI integration disabled")


def available() -> bool:
    return _COAP_BIN is not None


# ── Low-level CoAP helpers ─────────────────────────────────────────────────────

def _coap(method: str, uri: str, username: str, password: str,
          payload: str | None = None, timeout: int = 10) -> dict | list | None:
    cmd = [
        _COAP_BIN,
        "-m", method,
        "-u", username,
        "-k", password,
    ]
    if payload:
        cmd += ["-e", payload]
    cmd.append(uri)

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    output = result.stdout.strip()

    if not output:
        log.info("TRADFRI _coap %s %s: empty output (rc=%d) stderr=%r",
                 method, uri, result.returncode, result.stderr.strip()[:200])
        if result.returncode != 0:
            raise RuntimeError(f"CoAP {method} failed (rc={result.returncode}): {result.stderr.strip()[:300]}")
        return None

    # libcoap3 sometimes prints extra lines before the JSON payload.
    # Take whichever JSON start marker ([ or {) appears first in the output.
    pos_arr = output.find("[")
    pos_obj = output.find("{")
    if pos_arr == -1 and pos_obj == -1:
        raise RuntimeError(f"No JSON in CoAP response: {output[:200]}")
    elif pos_arr == -1:
        start = pos_obj
    elif pos_obj == -1:
        start = pos_arr
    else:
        start = min(pos_arr, pos_obj)

    decoder = json.JSONDecoder()
    results = []
    pos = start
    while pos < len(output):
        try:
            obj, end = decoder.raw_decode(output, pos)
            results.append(obj)
            pos = end
            while pos < len(output) and output[pos] in " \t\n\r":
                pos += 1
        except json.JSONDecodeError:
            break

    if len(results) > 1:
        log.info("TRADFRI _coap %s %s: got %d JSON values: %s",
                 method, uri, len(results), results[1:])

    return results[0]


def _uri(host: str, path: str) -> str:
    return f"coaps://{host}:5684/{path.lstrip('/')}"


# ── Pairing ────────────────────────────────────────────────────────────────────

def _pair_sync(host: str, security_code: str) -> tuple[str, str]:
    # Strip surrounding whitespace and dashes only — preserve original case
    code = security_code.strip().replace("-", "").replace(" ", "")
    psk_id = f"homedevices-{uuid.uuid4().hex[:8]}"
    payload = json.dumps({"9090": psk_id})

    cmd = [
        _COAP_BIN,
        "-m", "post",
        "-u", "Client_identity",
        "-k", code,
        "-e", payload,
        _uri(host, "/15011/9063"),
    ]
    log.info("TRADFRI pair command: %s", " ".join(cmd))

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=20)

    output = result.stdout.strip()
    stderr = result.stderr.strip()
    log.info("TRADFRI pair stdout: %r", output)
    log.info("TRADFRI pair stderr: %r", stderr)
    log.info("TRADFRI pair returncode: %d", result.returncode)

    start = output.find("{")
    if start == -1:
        raise RuntimeError(
            f"No JSON from gateway (rc={result.returncode}). "
            f"stdout={output[:200]!r} stderr={stderr[:300]!r}"
        )

    data = json.loads(output[start:])
    psk = data.get("9091")
    if not psk:
        raise RuntimeError(f"PSK field (9091) missing from gateway response: {data}")

    return psk_id, psk


async def pair(host: str, security_code: str) -> tuple[str, str]:
    if not available():
        raise RuntimeError("No coap-client binary found in container")
    return await asyncio.to_thread(_pair_sync, host, security_code)


# ── Device capability cache ────────────────────────────────────────────────────

# Cached per device_id — capabilities don't change after pairing
_caps_cache: dict[int, dict] = {}


def _fetch_device_caps(host: str, psk_id: str, psk: str, device_id: int) -> dict:
    """Fetch light capabilities for one device (cached after first call)."""
    if device_id in _caps_cache:
        return _caps_cache[device_id]
    caps = {"has_color_temp": False, "has_color": False, "color_temp": None}
    try:
        d = _coap("get", _uri(host, f"/15001/{device_id}"), psk_id, psk)
        if d and isinstance(d, dict):
            light = (d.get("3311") or [{}])[0]
            caps = {
                "has_color_temp": "5711" in light,
                "has_color": "5707" in light or "5709" in light,
                "color_temp": int(light["5711"]) if "5711" in light else None,
            }
            _caps_cache[device_id] = caps
            log.info("TRADFRI device %s caps: %s", device_id, caps)
    except Exception as e:
        log.debug("TRADFRI: failed to get device caps %s: %s", device_id, e)
    return caps


# ── Group polling ──────────────────────────────────────────────────────────────

def _fetch_group(host: str, psk_id: str, psk: str, gid: int) -> dict | None:
    try:
        g = _coap("get", _uri(host, f"/15004/{gid}"), psk_id, psk)
        if not g or not isinstance(g, dict):
            return None

        member_ids: list[int] = (
            g.get("9018", {}).get("15002", {}).get("9003", [])
        )

        # Fetch first member's capabilities (cached after first poll)
        caps = {"has_color_temp": False, "has_color": False, "color_temp": None}
        if member_ids:
            caps = _fetch_device_caps(host, psk_id, psk, member_ids[0])

        return {
            "id": gid,
            "name": g.get("9001", f"Group {gid}"),
            "state": bool(g.get("5850", 0)),
            "dimmer": int(g.get("5851", 0)),
            "member_count": len(member_ids),
            **caps,
        }
    except Exception as e:
        log.info("TRADFRI: failed to get group %s: %s", gid, e)
    return None


def _get_groups_sync(host: str, psk_id: str, psk: str) -> list[dict]:
    group_ids = _coap("get", _uri(host, "/15004"), psk_id, psk)
    log.info("TRADFRI /15004 raw response: %s", group_ids)
    if not group_ids:
        return []

    return [r for gid in group_ids
            if (r := _fetch_group(host, psk_id, psk, gid)) is not None]


async def get_groups(host: str, psk_id: str, psk: str) -> list[dict]:
    if not available():
        return []
    return await asyncio.to_thread(_get_groups_sync, host, psk_id, psk)


# ── Group control ──────────────────────────────────────────────────────────────

def _put_group_sync(host: str, psk_id: str, psk: str, group_id: int, payload: dict) -> None:
    _coap("put", _uri(host, f"/15004/{group_id}"), psk_id, psk,
          payload=json.dumps(payload))


async def set_group_state(host: str, psk_id: str, psk: str, group_id: int, state: bool) -> None:
    if not available():
        raise RuntimeError("No coap-client binary")
    await asyncio.to_thread(_put_group_sync, host, psk_id, psk, group_id, {"5850": int(state)})


async def set_group_dimmer(host: str, psk_id: str, psk: str, group_id: int, dimmer: int) -> None:
    if not available():
        raise RuntimeError("No coap-client binary")
    dimmer = max(0, min(254, int(dimmer)))
    await asyncio.to_thread(_put_group_sync, host, psk_id, psk, group_id, {"5851": dimmer})


async def set_group_color_temp(host: str, psk_id: str, psk: str,
                                group_id: int, mireds: int) -> None:
    """Set color temperature for a group. mireds: 250 (cool/4000K) – 454 (warm/2200K)."""
    if not available():
        raise RuntimeError("No coap-client binary")
    mireds = max(250, min(454, int(mireds)))
    await asyncio.to_thread(_put_group_sync, host, psk_id, psk, group_id, {"5711": mireds})


def _put_device_sync(host: str, psk_id: str, psk: str, device_id: int, payload: dict) -> None:
    _coap("put", _uri(host, f"/15001/{device_id}"), psk_id, psk,
          payload=json.dumps({"3311": [payload]}))


async def set_device_color_temp(host: str, psk_id: str, psk: str,
                                 device_id: int, mireds: int) -> None:
    """Set color temperature on an individual device (fallback if group CT fails)."""
    if not available():
        raise RuntimeError("No coap-client binary")
    mireds = max(250, min(454, int(mireds)))
    await asyncio.to_thread(_put_device_sync, host, psk_id, psk, device_id, {"5711": mireds})
