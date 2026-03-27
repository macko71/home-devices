"""
UniFi poller — queries the UniFi router for connected clients.
Acts as a gold-source discovery feed: every connected device appears
in the registry with WiFi signal / connection type enrichment.

Supports two auth modes (in priority order):
  1. API key  — set UNIFI_API_KEY  (recommended, no 2FA issues)
  2. Username/password — set UNIFI_USER + UNIFI_PASS (legacy)
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

import httpx

from app.config import settings
from app.models.device import DeviceState, OnlineStatus
from app.services import device_registry
from app.services.discovery.coordinator import _make_device

log = logging.getLogger(__name__)

_session_cookies: dict = {}
_last_scan_at: datetime | None = None


def last_scan_at() -> datetime | None:
    return _last_scan_at


def _auth_headers() -> dict:
    if settings.unifi_api_key:
        return {"X-API-KEY": settings.unifi_api_key}
    return {}


async def _login(client: httpx.AsyncClient) -> bool:
    """Username/password login — only used when no API key is configured."""
    try:
        r = await client.post(
            f"https://{settings.unifi_host}/api/auth/login",
            json={"username": settings.unifi_user, "password": settings.unifi_pass},
        )
        if r.status_code == 200:
            _session_cookies.update(dict(r.cookies))
            return True
        log.warning("UniFi login failed: HTTP %d", r.status_code)
    except Exception as e:
        log.debug("UniFi login error: %s", e)
    return False


async def fetch_infrastructure() -> list[dict]:
    """Fetch UniFi managed network devices (switches, APs, gateways)."""
    if not settings.unifi_configured:
        return []
    url = f"https://{settings.unifi_host}/proxy/network/api/s/default/stat/device"
    headers = _auth_headers()
    async with httpx.AsyncClient(verify=False, timeout=10,
                                  cookies=_session_cookies) as client:
        try:
            r = await client.get(url, headers=headers)
            if r.status_code == 200:
                return r.json().get("data", [])
        except Exception as e:
            log.debug("UniFi infrastructure fetch error: %s", e)
    return []


async def get_topology() -> dict:
    """Build a network topology tree from UniFi infrastructure + client data."""
    infra_list, clients = await asyncio.gather(fetch_infrastructure(), fetch_clients())

    # Index infrastructure by MAC
    infra_by_mac: dict[str, dict] = {d["mac"]: d for d in infra_list if "mac" in d}

    # Build a MAC → registry device index for enrichment
    from app.services import device_registry as _reg
    from app.models.device import DeviceState
    reg_by_mac: dict[str, object] = {}
    for dev in _reg.get_all():
        if dev.mac:
            reg_by_mac[dev.mac.lower()] = dev

    def _enrich(mac: str, fallback_name: str, ip: str) -> dict:
        """Merge UniFi client info with registry data (user name, device type, room)."""
        dev = reg_by_mac.get(mac.lower())
        return {
            "mac": mac,
            "ip": ip,
            "hostname": (dev.name if dev and dev.name != ip else None) or fallback_name,
            "device_type": dev.device_type if dev else "UNKNOWN",
            "room": dev.room if dev else None,
            "vendor": (dev.metadata.get("vendor") if dev else None),
        }

    def _client_entry(c: dict) -> dict:
        mac = c.get("mac", "")
        fallback = c.get("hostname") or c.get("name") or mac
        base = _enrich(mac, fallback, c.get("ip", ""))
        base.update({
            "is_wired": c.get("is_wired", False),
            "signal": c.get("signal"),
            "essid": c.get("essid"),
        })
        return base

    # Find client MACs that appear as ap_mac for other clients
    # — these are non-UniFi APs (e.g. Apple AirPort) acting as relay points
    all_ap_macs = {c.get("ap_mac") for c in clients if c.get("ap_mac")}
    client_macs = {c["mac"] for c in clients if "mac" in c}
    relay_macs = all_ap_macs & client_macs - set(infra_by_mac.keys())

    # Index clients by MAC for relay lookup
    clients_by_mac: dict[str, dict] = {c["mac"]: c for c in clients if "mac" in c}

    # Build relay nodes: non-UniFi devices that have clients connected through them
    relay_nodes: dict[str, dict] = {}
    for mac in relay_macs:
        c = clients_by_mac.get(mac, {})
        enriched = _enrich(mac, c.get("hostname") or c.get("name") or mac, c.get("ip", ""))
        relay_nodes[mac] = {
            "mac": mac,
            "name": enriched["hostname"],
            "model": enriched.get("vendor", ""),
            "type": "relay",  # third-party AP
            "ip": enriched["ip"],
            "state": 1,
            "is_wired": c.get("is_wired", False),
            "signal": c.get("signal"),
            "uplink_mac": c.get("ap_mac") or c.get("sw_mac"),
            "uplink_port": c.get("sw_port"),
            "clients": [],
            "children": [],
        }

    # Group clients by their uplink (UniFi infra or relay node)
    clients_by_uplink: dict[str, list[dict]] = {}
    for c in clients:
        mac = c.get("mac", "")
        if mac in relay_macs:
            # This client IS a relay node — don't list it as a leaf client
            continue
        uplink_mac = c.get("ap_mac") or c.get("sw_mac")
        if uplink_mac:
            clients_by_uplink.setdefault(uplink_mac, []).append(_client_entry(c))

    # Assign clients to relay nodes
    for mac, node in relay_nodes.items():
        node["clients"] = clients_by_uplink.get(mac, [])
        node["client_count"] = len(node["clients"])

    # Assign relay nodes as children of their UniFi parent
    relays_by_parent: dict[str, list[dict]] = {}
    for mac, node in relay_nodes.items():
        parent = node.get("uplink_mac")
        if parent and parent in infra_by_mac:
            relays_by_parent.setdefault(parent, []).append(node)

    def _node(d: dict) -> dict:
        mac = d.get("mac", "")
        uplink_mac = (d.get("uplink") or {}).get("uplink_mac", "")
        infra_children = [
            child_mac for child_mac, child in infra_by_mac.items()
            if (child.get("uplink") or {}).get("uplink_mac") == mac
        ]
        direct_clients = [
            e for e in clients_by_uplink.get(mac, [])
            if e["mac"] not in relay_macs
        ]
        return {
            "mac": mac,
            "name": d.get("name") or d.get("hostname") or mac,
            "model": d.get("model", ""),
            "type": d.get("type", ""),
            "ip": d.get("ip", ""),
            "state": d.get("state", 0),
            "uplink_mac": uplink_mac if uplink_mac in infra_by_mac else None,
            "uplink_port": (d.get("uplink") or {}).get("port_idx"),
            "clients": direct_clients,
            "client_count": len(direct_clients) + sum(
                n["client_count"] for n in relays_by_parent.get(mac, [])
            ),
            "children": (
                [_node(infra_by_mac[m]) for m in infra_children] +
                relays_by_parent.get(mac, [])
            ),
        }

    roots = [
        _node(d) for d in infra_list
        if (d.get("uplink") or {}).get("uplink_mac", "") not in infra_by_mac
    ]

    # Collect every MAC already placed in the topology
    all_topology_macs: set[str] = (
        {d.get("mac", "").lower() for d in infra_list} |
        {c.get("mac", "").lower() for c in clients}
    )

    def _subnet24(ip: str) -> str:
        """Return the /24 prefix of an IP, e.g. '192.168.2'."""
        parts = ip.split(".")
        return ".".join(parts[:3]) if len(parts) == 4 else ""

    # Registry devices not seen by UniFi at all
    unseen = [
        dev for dev in _reg.get_all()
        if dev.mac and dev.mac.lower() not in all_topology_macs
    ]

    # Attach locally-discovered clients to relay nodes by /24 subnet heuristic.
    # AirPort in bridge mode: devices share the same /24 as the relay's IP.
    # AirPort in NAT mode: devices are on a different subnet → fall through to unmanaged.
    relay_subnets = {mac: _subnet24(node["ip"]) for mac, node in relay_nodes.items()}
    unmanaged: list[dict] = []
    for dev in unseen:
        subnet = _subnet24(dev.ip)
        matched = False
        for rmac, rsub in relay_subnets.items():
            if rsub and subnet == rsub and dev.ip != relay_nodes[rmac]["ip"]:
                relay_nodes[rmac]["clients"].append({
                    "mac": dev.mac or "",
                    "ip": dev.ip,
                    "hostname": dev.name,
                    "device_type": dev.device_type,
                    "room": dev.room,
                    "vendor": dev.metadata.get("vendor"),
                    "is_wired": False,
                    "signal": None,
                    "local_only": True,  # discovered locally, not via UniFi
                })
                relay_nodes[rmac]["client_count"] += 1
                matched = True
                break
        if not matched:
            unmanaged.append({
                "mac": dev.mac or "",
                "ip": dev.ip,
                "hostname": dev.name,
                "device_type": dev.device_type,
                "room": dev.room,
                "vendor": dev.metadata.get("vendor"),
                "online_status": dev.online_status,
            })

    return {
        "roots": roots,
        "unmanaged": unmanaged,
        "total_infrastructure": len(infra_list),
        "total_clients": len(clients),
        "relay_count": len(relay_nodes),
    }


async def fetch_clients() -> list[dict]:
    if not settings.unifi_configured:
        return []

    url = f"https://{settings.unifi_host}/proxy/network/api/s/default/stat/sta"
    headers = _auth_headers()

    async with httpx.AsyncClient(verify=False, timeout=10,
                                  cookies=_session_cookies) as client:
        for attempt in range(2):
            try:
                r = await client.get(url, headers=headers)
                if r.status_code == 401:
                    if settings.unifi_api_key:
                        log.warning("UniFi API key rejected (HTTP 401)")
                        break
                    if attempt == 0 and await _login(client):
                        client.cookies.update(_session_cookies)
                        continue
                    break
                if r.status_code == 200:
                    return r.json().get("data", [])
                log.warning("UniFi unexpected status: %d", r.status_code)
                break
            except Exception as e:
                log.debug("UniFi fetch error: %s", e)
                break
    return []


async def _process_clients(clients: list[dict]) -> None:
    global _last_scan_at
    now = datetime.now(timezone.utc)
    for c in clients:
        mac = c.get("mac", "").lower()
        ip = c.get("ip", "")
        if not mac or not ip:
            continue

        device_id = DeviceState.make_id(mac, ip)
        existing = device_registry.get(device_id)

        unifi_meta = {
            "unifi_signal": c.get("signal"),
            "unifi_connection": "wired" if c.get("is_wired") else f"wifi:{c.get('essid', '')}",
            "unifi_hostname": c.get("hostname", ""),
        }

        if existing:
            updated = existing.model_copy(update={
                "ip": ip,
                "online_status": OnlineStatus.ONLINE,
                "last_seen": now,
                "hostname": c.get("hostname") or existing.hostname,
                "metadata": {**existing.metadata, **unifi_meta},
            })
            await device_registry.update(updated)
        else:
            name = c.get("name") or c.get("hostname") or mac
            device = _make_device(ip=ip, mac=mac, name=name,
                                  hostname=c.get("hostname"), metadata=unifi_meta)
            await device_registry.update(device)
    _last_scan_at = now


class UniFiPoller:
    name = "unifi"
    interval = settings.unifi_poll_interval

    async def start(self) -> None:
        if not settings.unifi_configured:
            log.info("UniFi poller disabled — set UNIFI_API_KEY (or UNIFI_USER+UNIFI_PASS) to enable")
            return
        auth_mode = "API key" if settings.unifi_api_key else "username/password"
        asyncio.ensure_future(self._loop())
        log.info("UniFi poller started (every %ds, host: %s, auth: %s)",
                 self.interval, settings.unifi_host, auth_mode)

    async def _loop(self) -> None:
        await asyncio.sleep(3)
        while True:
            try:
                clients = await fetch_clients()
                if clients:
                    await _process_clients(clients)
                    log.debug("UniFi: %d clients processed", len(clients))
            except Exception:
                log.exception("UniFi poller error")
            await asyncio.sleep(self.interval)


poller = UniFiPoller()
