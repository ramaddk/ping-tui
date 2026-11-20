import asyncio

from ping_tui.models import PingResult
from ping_tui.ping import ping


class FakeProcess:
    def __init__(self, output: bytes, returncode: int) -> None:
        self.output = output
        self.returncode = returncode

    async def communicate(self) -> tuple[bytes, bytes]:
        return self.output, b""


def test_ping_parses_latency(monkeypatch) -> None:
    async def fake_process(*args, **kwargs) -> FakeProcess:
        return FakeProcess(b"64 bytes from host: time=12.34 ms", 0)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_process)
    result = asyncio.run(ping("example.com"))

    assert isinstance(result, PingResult)
    assert result.latency_ms == 12.34


def test_ping_returns_none_for_unreachable_host(monkeypatch) -> None:
    async def fake_process(*args, **kwargs) -> FakeProcess:
        return FakeProcess(b"", 1)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_process)
    result = asyncio.run(ping("unreachable.invalid"))

    assert result.latency_ms is None
