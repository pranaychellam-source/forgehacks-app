import pytest

from src.empower import counties


def raw(*rows):
    keys = ["FIPS_Code", "County", "State", "Power_Dependent_Devices_DME", "Medicare_Benes"]
    return {"features": [{"attributes": dict(zip(keys, r))} for r in rows]}


def test_rows_are_kept_with_their_counts():
    out = counties(raw(("26001", "Alcona", "MI", 215, 4403)), "26")
    assert out == [{"fips": "26001", "name": "Alcona", "people": 215, "medicare": 4403}]


def test_missing_count_is_left_out_not_shown_as_zero():
    assert counties(raw(("26001", "Alcona", "MI", None, 4403)), "26") == []


@pytest.mark.parametrize("rows", [
    [("39001", "Adams", "OH", 5, 10)],                                   # wrong state
    [("2601", "Short", "MI", 5, 10)],                                     # bad code
    [("26001", "A", "MI", 5, 10), ("26001", "A", "MI", 5, 10)],          # twice
    [("26001", "A", "MI", 50, 10)],                                       # more users than Medicare
])
def test_bad_rows_stop_the_build(rows):
    with pytest.raises(ValueError):
        counties(raw(*rows), "26")
