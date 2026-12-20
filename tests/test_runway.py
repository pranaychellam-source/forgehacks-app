import pytest

from src.runway import runway_hours, runs_out_first


def test_runway_basic():
    # 1000 Wh battery, 100 W device, 85% efficiency -> 8.5 hours
    assert runway_hours(1000, 100) == pytest.approx(8.5)


def test_runway_rejects_bad_input():
    with pytest.raises(ValueError):
        runway_hours(1000, 0)
    with pytest.raises(ValueError):
        runway_hours(-1, 100)


@pytest.mark.parametrize("runway,low,high,expected", [
    (5, 10, 40, "runs_out"),
    (20, 10, 40, "at_risk"),
    (50, 10, 40, "covered"),
    (40, 10, 40, "covered"),
])
def test_runs_out_first(runway, low, high, expected):
    assert runs_out_first(runway, low, high) == expected
