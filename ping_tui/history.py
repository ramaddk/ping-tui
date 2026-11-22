import asyncio
import json
import os
from datetime import datetime, timedelta
from pathlib import Path

from .models import PingResult

HISTORY_RETENTION_DAYS = 90


def _retention_cutoff() -> datetime:
    return datetime.now() - timedelta(days=HISTORY_RETENTION_DAYS)


def _retain_history(history: dict[str, list[PingResult]]) -> dict[str, list[PingResult]]:
    cutoff = _retention_cutoff()
    return {
        host: [result for result in results if result.timestamp >= cutoff]
        for host, results in history.items()
    }


def summarize_results(results: list[PingResult]) -> dict[str, float | int]:
    """Summarize ping results for a time range."""
    successful = [result.latency_ms for result in results if result.latency_ms is not None]
    failed = len(results) - len(successful)
    return {
        "total": len(results),
        "successful": len(successful),
        "failed": failed,
        "minimum": min(successful, default=0.0),
        "average": sum(successful) / len(successful) if successful else 0.0,
        "maximum": max(successful, default=0.0),
        "loss": failed / len(results) * 100 if results else 0.0,
    }


def summarize_history(history: dict[str, list[PingResult]]) -> dict[str, float | int]:
    """Summarize results across all hosts."""
    return summarize_results([result for results in history.values() for result in results])


def lifetime_graph(history: dict[str, list[PingResult]], width: int = 40) -> list[str]:
    """Create compact sparkline rows from lifetime successful samples."""
    bars = "▁▂▃▄▅▆▇█"
    rows: list[str] = []
    width = max(1, width)
    values = [
        result.latency_ms
        for results in history.values()
        for result in results
        if result.latency_ms is not None
    ]
    maximum = max(values, default=1.0)
    for host, results in history.items():
        samples = [result.latency_ms for result in results if result.latency_ms is not None]
        if not samples:
            rows.append(f"{host:<16} {'·' * width} no data")
            continue
        bucket_size = max(1, (len(samples) + width - 1) // width)
        buckets = [samples[index:index + bucket_size] for index in range(0, len(samples), bucket_size)]
        points = [sum(bucket) / len(bucket) for bucket in buckets][-width:]
        sparkline = "".join(bars[min(len(bars) - 1, int(value / maximum * len(bars)))] for value in points)
        sparkline = sparkline.rjust(width, "·")
        rows.append(f"{host:<16} {sparkline}")
    return rows


def history_path() -> Path:
    """Return the configured persistent history path."""
    configured = os.environ.get("PING_TUI_HISTORY")
    if configured:
        return Path(configured).expanduser()
    return Path.home() / ".config" / "ping-tui" / "history.jsonl"


def _append_record(path: Path, host: str, result: PingResult) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        retained = _retain_history(_read_history(path))
        records = [
            {"timestamp": item.timestamp.isoformat(), "host": saved_host, "latency_ms": item.latency_ms}
            for saved_host, results in retained.items()
            for item in results
        ]
        path.write_text("".join(json.dumps(record, separators=(",", ":")) + "\n" for record in records), encoding="utf-8")
    record = {
        "timestamp": result.timestamp.isoformat(),
        "host": host,
        "latency_ms": result.latency_ms,
    }
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record, separators=(",", ":")) + "\n")


async def append_result(host: str, result: PingResult) -> None:
    """Append one ping result without blocking the UI event loop."""
    await asyncio.to_thread(_append_record, history_path(), host, result)


def _read_history(path: Path) -> dict[str, list[PingResult]]:
    history: dict[str, list[PingResult]] = {}
    if not path.exists():
        return history
    with path.open(encoding="utf-8") as file:
        for line in file:
            try:
                record = json.loads(line)
                host = str(record["host"])
                timestamp = datetime.fromisoformat(record["timestamp"])
                latency = record.get("latency_ms")
                history.setdefault(host, []).append(PingResult(timestamp, latency))
            except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                continue
    return _retain_history(history)


def _clear_history(path: Path) -> None:
    if path.exists():
        path.unlink()


async def clear_history() -> None:
    """Delete all persistent ping history."""
    await asyncio.to_thread(_clear_history, history_path())


async def load_history() -> dict[str, list[PingResult]]:
    """Load persistent ping history without blocking the UI event loop."""
    return await asyncio.to_thread(_read_history, history_path())
