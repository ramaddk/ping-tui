from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class PingResult:
    timestamp: datetime
    latency_ms: float | None
