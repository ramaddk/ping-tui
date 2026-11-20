import asyncio
import json
from datetime import datetime

from ping_tui.history import append_result, clear_history, lifetime_graph, load_history
from ping_tui.models import PingResult


def test_history_appends_and_loads_results(monkeypatch, tmp_path) -> None:
    path = tmp_path / "history.jsonl"
    monkeypatch.setenv("PING_TUI_HISTORY", str(path))
    result = PingResult(datetime(2026, 11, 20, 12, 0, 0), 12.5)

    asyncio.run(append_result("example.com", result))
    asyncio.run(append_result("example.com", PingResult(result.timestamp, None)))
    loaded = asyncio.run(load_history())

    assert [item.latency_ms for item in loaded["example.com"]] == [12.5, None]
    assert len(path.read_text(encoding="utf-8").splitlines()) == 2


def test_history_ignores_invalid_lines(monkeypatch, tmp_path) -> None:
    path = tmp_path / "history.jsonl"
    path.write_text(json.dumps({"invalid": True}) + "\nnot json\n", encoding="utf-8")
    monkeypatch.setenv("PING_TUI_HISTORY", str(path))

    assert asyncio.run(load_history()) == {}


def test_history_retains_recent_records(monkeypatch, tmp_path) -> None:
    path = tmp_path / "history.jsonl"
    monkeypatch.setenv("PING_TUI_HISTORY", str(path))
    old = PingResult(datetime(2020, 1, 1), 10.0)
    recent = PingResult(datetime.now(), 20.0)
    asyncio.run(append_result("example.com", old))
    asyncio.run(append_result("example.com", recent))

    loaded = asyncio.run(load_history())

    assert [item.latency_ms for item in loaded["example.com"]] == [20.0]


def test_clear_history(monkeypatch, tmp_path) -> None:
    path = tmp_path / "history.jsonl"
    monkeypatch.setenv("PING_TUI_HISTORY", str(path))
    asyncio.run(append_result("example.com", PingResult(datetime.now(), 20.0)))
    asyncio.run(clear_history())

    assert not path.exists()


def test_lifetime_graph_aggregates_samples() -> None:
    history = {
        "example.com": [
            PingResult(datetime(2026, 1, 1), 10.0),
            PingResult(datetime(2026, 1, 2), 20.0),
            PingResult(datetime(2026, 1, 3), None),
        ]
    }

    rows = lifetime_graph(history, width=8)

    assert rows[0].startswith("example.com")
    assert "avg" not in rows[0]
    assert "·" in rows[0]
