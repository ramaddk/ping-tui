import pytest

from ping_tui.app import record_ping_statistics


def stats() -> dict[str, float | int]:
    return {
        "total": 0,
        "successful": 0,
        "failed": 0,
        "minimum": 0.0,
        "average": 0.0,
        "maximum": 0.0,
        "loss": 0.0,
    }


def test_statistics_track_successful_latencies() -> None:
    values = stats()
    samples: list[float] = []

    for latency in (10.0, 20.0, 30.0):
        record_ping_statistics(values, samples, latency)

    assert values == {
        "total": 3,
        "successful": 3,
        "failed": 0,
        "minimum": 10.0,
        "average": 20.0,
        "maximum": 30.0,
        "loss": 0.0,
    }


def test_statistics_track_failures_and_loss() -> None:
    values = stats()
    samples: list[float] = []

    record_ping_statistics(values, samples, 10.0)
    record_ping_statistics(values, samples, None)
    record_ping_statistics(values, samples, None)

    assert values["total"] == 3
    assert values["successful"] == 1
    assert values["failed"] == 2
    assert values["loss"] == pytest.approx(66.66666666666667)
    assert values["average"] == 10.0


def test_statistics_keep_last_hundred_samples() -> None:
    values = stats()
    samples: list[float] = []

    for latency in range(101):
        record_ping_statistics(values, samples, float(latency))

    assert len(samples) == 100
    assert samples[0] == 1.0
    assert values["minimum"] == 1.0
