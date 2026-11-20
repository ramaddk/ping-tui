import pytest

from ping_tui.app import parse_args


def test_parse_hosts_and_interval() -> None:
    options = parse_args(["--interval", "5", "dr.dk", "8.8.8.8"])

    assert options.interval == 5
    assert options.hosts == ["dr.dk", "8.8.8.8"]


def test_default_interval() -> None:
    assert parse_args(["dr.dk"]).interval == 1


@pytest.mark.parametrize("interval", [0, 61, -1])
def test_interval_must_be_between_one_and_sixty(interval: int) -> None:
    with pytest.raises(SystemExit):
        parse_args(["--interval", str(interval)])


def test_empty_host_is_rejected() -> None:
    with pytest.raises(SystemExit):
        parse_args([" "])
