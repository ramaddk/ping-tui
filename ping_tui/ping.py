import asyncio
import re
import socket
import sys
from datetime import datetime

from .models import PingResult


def _timeout_args() -> tuple[str, str]:
    if sys.platform == "darwin":
        return ("-W", "1000")
    return ("-W", "1")


def _parse_traceroute_hops(output: str) -> list[str]:
    """Extract unique hop addresses or names from traceroute output."""
    hops: list[str] = []
    for line in output.splitlines():
        match = re.match(r"\s*\d+\s+(\S+)", line)
        if match is None:
            continue
        hop = match.group(1).strip("()")
        if hop != "*" and hop not in hops:
            hops.append(hop)
    return hops


async def trace_route(endpoint: str, max_hops: int = 12, timeout: int = 20) -> list[str]:
    """Discover available hop addresses using the system traceroute command."""
    process = await asyncio.create_subprocess_exec(
        "traceroute",
        "-m",
        str(max_hops),
        "-q",
        "1",
        "-w",
        "1",
        endpoint,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        process.kill()
        stdout, _ = await process.communicate()
    return _parse_traceroute_hops(stdout.decode(errors="replace"))


async def resolve_hop(hop: str) -> str:
    """Resolve a hop address to a reverse-DNS name when available."""
    try:
        name, _, _ = await asyncio.to_thread(socket.gethostbyaddr, hop)
    except (OSError, socket.herror):
        return hop
    return f"{name} ({hop})"


async def ping(host: str, timeout: int = 1) -> PingResult:
    """Send one system ping and return its timestamp and latency."""
    started = datetime.now()
    process = await asyncio.create_subprocess_exec(
        "ping",
        "-c",
        "1",
        *_timeout_args(),
        host,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, _ = await process.communicate()

    if process.returncode != 0:
        return PingResult(started, None)

    output = stdout.decode(errors="replace")
    match = re.search(r"time[=<]([0-9.]+)\s*ms", output)
    latency = float(match.group(1)) if match else None
    return PingResult(started, latency)
