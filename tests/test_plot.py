from datetime import datetime, timedelta

from ping_tui.app import ScatterPlot
from ping_tui.models import PingResult


def result(seconds: int, latency: float) -> PingResult:
    return PingResult(datetime(2026, 1, 1, 12, 0, 0) + timedelta(seconds=seconds), latency)


def test_plot_keeps_fifo_history(monkeypatch) -> None:
    plot = ScatterPlot()
    monkeypatch.setattr(plot, "update", lambda content: None)

    plot.add_result("host", result(0, 10))
    plot.add_result("host", result(1, 10))

    assert len(plot.results["host"]) == 1
    assert plot.results["host"][0].timestamp == result(1, 10).timestamp


def test_plot_supports_multiple_selected_hosts(monkeypatch) -> None:
    plot = ScatterPlot()
    monkeypatch.setattr(plot, "update", lambda content: None)

    plot.set_selected_hosts({"one", "two"})

    assert plot.selected_hosts == {"one", "two"}


def test_plot_removes_host_history(monkeypatch) -> None:
    plot = ScatterPlot()
    monkeypatch.setattr(plot, "update", lambda content: None)
    plot.results["host"] = [result(0, 10)]

    plot.remove_host("host")

    assert "host" not in plot.results
