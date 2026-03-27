"""
ARP table discovery — reads /proc/net/arp (Linux only, requires host network mode).
Falls back to `ip neigh` command if /proc/net/arp is unavailable.
"""
from __future__ import annotations

import asyncio
import logging
import socket
from pathlib import Path

log = logging.getLogger(__name__)

ARP_FLAGS_COMPLETE = "0x2"


async def read_arp_table() -> list[dict]:
    """Return list of {ip, mac, hostname} dicts for all complete ARP entries."""
    entries = _read_proc_arp()
    if not entries:
        entries = await _read_ip_neigh()
    # Resolve hostnames concurrently (best-effort, short timeout)
    results = await asyncio.gather(
        *[_enrich(e) for e in entries], return_exceptions=True
    )
    return [r for r in results if isinstance(r, dict)]


def _read_proc_arp() -> list[dict]:
    proc_arp = Path("/proc/net/arp")
    if not proc_arp.exists():
        return []
    entries = []
    try:
        lines = proc_arp.read_text().splitlines()
        for line in lines[1:]:  # skip header
            parts = line.split()
            if len(parts) < 4:
                continue
            ip, _hw_type, flags, mac = parts[0], parts[1], parts[2], parts[3]
            if flags == ARP_FLAGS_COMPLETE and mac != "00:00:00:00:00:00":
                entries.append({"ip": ip, "mac": mac})
    except Exception as e:
        log.warning("Failed to read /proc/net/arp: %s", e)
    return entries


async def _read_ip_neigh() -> list[dict]:
    try:
        proc = await asyncio.create_subprocess_exec(
            "ip", "neigh",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
        entries = []
        for line in stdout.decode().splitlines():
            # format: IP dev IFACE lladdr MAC state STATE
            parts = line.split()
            if "lladdr" in parts and "REACHABLE" in parts or "STALE" in parts:
                ip = parts[0]
                mac_idx = parts.index("lladdr") + 1
                mac = parts[mac_idx]
                entries.append({"ip": ip, "mac": mac})
        return entries
    except Exception as e:
        log.warning("Failed to run `ip neigh`: %s", e)
        return []


async def _enrich(entry: dict) -> dict:
    hostname = await _resolve_hostname(entry["ip"])
    return {**entry, "hostname": hostname}


async def _resolve_hostname(ip: str) -> str | None:
    loop = asyncio.get_event_loop()
    try:
        result = await asyncio.wait_for(
            loop.run_in_executor(None, socket.gethostbyaddr, ip),
            timeout=1.0,
        )
        return result[0]
    except Exception:
        return None
