import asyncio
import re
import sys
from datetime import datetime

from .models import PingResult


def _timeout_args() -> tuple[str, str]:
    if sys.platform == "darwin":
        return ("-W", "1000")
    return ("-W", "1")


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
