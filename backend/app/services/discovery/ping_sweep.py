"""
Async ping sweep of the configured subnet.
Runs as a low-priority background task to catch devices not yet in ARP table.
"""
from __future__ import annotations

import asyncio
import ipaddress
import logging

log = logging.getLogger(__name__)

PING_CONCURRENCY = 30   # simultaneous pings
PING_TIMEOUT_S = 1


async def sweep(cidr: str) -> list[str]:
    """Return list of IPs that responded to ping."""
    network = ipaddress.ip_network(cidr, strict=False)
    hosts = [str(h) for h in network.hosts()]
    sem = asyncio.Semaphore(PING_CONCURRENCY)
    results = await asyncio.gather(*[_ping(ip, sem) for ip in hosts])
    alive = [ip for ip, ok in zip(hosts, results) if ok]
    log.debug("Ping sweep %s: %d/%d hosts alive", cidr, len(alive), len(hosts))
    return alive


async def _ping(ip: str, sem: asyncio.Semaphore) -> bool:
    async with sem:
        try:
            proc = await asyncio.create_subprocess_exec(
                "ping", "-c", "1", "-W", str(PING_TIMEOUT_S), ip,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.wait_for(proc.wait(), timeout=PING_TIMEOUT_S + 1)
            return proc.returncode == 0
        except Exception:
            return False
