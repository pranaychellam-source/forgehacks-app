import numpy as np
import pandas as pd
import pytest

from src import weather as w
from src import weather_bulk as b


def test_same_features_as_the_archive_way(monkeypatch):
    rng = np.random.default_rng(0)
    n = 24 * 5
    index = pd.date_range(b.FIRST, periods=n, freq="h")
    snow = rng.choice([0, 0.4], n)
    raw = {"temperature_2m": rng.uniform(-6, 5, n), "wind_gusts_10m": rng.uniform(1, 30, n),
           "snowfall_water_equivalent": snow, "precipitation": snow + rng.choice([0, 0.2, 1.5], n)}
    monkeypatch.setattr(b, "hourly", lambda v, points: raw[v][None].astype("float32"))
    points = pd.DataFrame({"fips_code": ["26031"]})
    start = pd.Timestamp("2014-01-03 04:20")
    got = b.weather_at(["26031"], [start], points).iloc[0]
    frame = pd.DataFrame({"temperature_2m": raw["temperature_2m"], "snowfall": snow * 0.7,
                          "rain": raw["precipitation"] - snow,
                          "wind_gusts_10m": raw["wind_gusts_10m"] * 3.6}, index=index)
    before, after = w.event_hours(start)
    want = {**w.weather_features(frame.loc[before], "_before"), **w.weather_features(frame.loc[after], "_after")}
    assert got["ice_hours_before"] + got["ice_hours_after"] > 0
    assert got.to_dict() == pytest.approx({k: want[k] for k in got.index}, abs=0.01)


def test_grid_points_are_nearest_and_leave_out_far_states():
    p = b.grid_points({"26031": (45.60, -84.49), "02013": (55.0, -161.0)})
    assert list(p["fips_code"]) == ["26031"]
    assert (p["row"][0] / 4 - 90, p["col"][0] / 4 - 180) == (45.5, -84.5)


def test_source_files_cover_every_hour_without_a_gap():
    starts = list(b.source_files().values())
    ends = [pd.Timestamp(year=y + 1, month=1, day=1) for y in b.YEAR_FILES]
    ends += [s + pd.Timedelta(hours=b.CHUNK_HOURS) for s in starts[len(ends):]]
    assert starts[0] == b.FIRST and ends[-1] == b.END
    assert all(nxt <= end for end, nxt in zip(ends, starts[1:]))
