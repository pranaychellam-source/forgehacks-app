import json
from datetime import date

import pandas as pd
import pytest

from src import weather
from src.weather import (DailyLimit, build_features, covering_file, cached_ranges,
                         event_hours, fetch_windows, plan_windows, weather_features)


def test_event_hours_are_the_12_hours_after_start():
    h = event_hours("2025-03-29 04:20")
    assert h[0] == pd.Timestamp("2025-03-29 05:00")
    assert h[-1] == pd.Timestamp("2025-03-29 16:00")
    assert len(h) == 12


def test_plan_windows_groups_events_within_14_days():
    starts = ["2025-03-01 10:00", "2025-03-05 22:00", "2025-03-14 03:00",  # one window
              "2025-03-20 00:00"]                                          # next window
    assert plan_windows(starts) == [(date(2025, 3, 1), date(2025, 3, 14)),
                                    (date(2025, 3, 20), date(2025, 3, 20))]


def test_plan_windows_event_crossing_midnight_needs_both_days():
    assert plan_windows(["2025-03-29 20:00"]) == [(date(2025, 3, 29), date(2025, 3, 30))]


def test_plan_windows_never_exceeds_14_days():
    starts = pd.date_range("2025-01-01", periods=60, freq="D")
    for a, b in plan_windows(starts):
        assert (b - a).days + 1 <= 14


def _hourly(temps, rain, snow=None, gust=None):
    n = len(temps)
    return pd.DataFrame({"temperature_2m": temps, "rain": rain,
                         "snowfall": snow or [0.0] * n, "wind_gusts_10m": gust or [10.0] * n})


def test_ice_signal_counts_rain_between_minus_2_and_1_degrees():
    h = _hourly(temps=[-3.0, -2.0, 0.0, 1.0, 1.5, 0.0],
                rain=[1.0, 1.0, 2.0, 0.5, 3.0, 0.0])
    f = weather_features(h)
    # -3 too cold, 1.5 too warm, last hour no rain: ice at -2, 0 and 1 degrees.
    assert f["ice_hours"] == 3
    assert f["ice_rain_mm"] == pytest.approx(3.5)
    assert f["rain_mm"] == pytest.approx(7.5)
    assert f["temp_min_c"] == -3.0


def test_features_sum_snow_and_take_max_gust():
    h = _hourly(temps=[-5.0, -6.0], rain=[0.0, 0.0], snow=[1.4, 2.1], gust=[40.0, 75.5])
    f = weather_features(h)
    assert f["snowfall_cm"] == pytest.approx(3.5)
    assert f["gust_max_kmh"] == 75.5
    assert f["ice_hours"] == 0
    assert f["hours_found"] == 2


def _fake_response(a, b):
    times = pd.date_range(pd.Timestamp(a), pd.Timestamp(b) + pd.Timedelta(hours=23), freq="h")
    n = len(times)
    return {"hourly": {"time": [t.strftime("%Y-%m-%dT%H:%M") for t in times],
                       "temperature_2m": [0.0] * n, "rain": [1.0] * n,
                       "snowfall": [0.0] * n, "wind_gusts_10m": [50.0] * n}}


def test_fetch_caches_and_never_fetches_twice(tmp_path):
    calls = []

    def fake(lat, lon, a, b):
        calls.append((a, b))
        return _fake_response(a, b)

    jobs = [("26031", 45.6, -84.5, date(2025, 3, 29), date(2025, 3, 30))]
    assert fetch_windows(jobs, fetch=fake, cache=tmp_path, pause=0)[:2] == (1, 0)
    assert fetch_windows(jobs, fetch=fake, cache=tmp_path, pause=0)[:2] == (0, 1)
    assert len(calls) == 1
    # A narrower window inside a cached one is also not fetched again.
    inner = [("26031", 45.6, -84.5, date(2025, 3, 30), date(2025, 3, 30))]
    assert fetch_windows(inner, fetch=fake, cache=tmp_path, pause=0)[0] == 0


def test_fetch_stops_cleanly_at_daily_limit_and_resumes(tmp_path):
    def limited(lat, lon, a, b):
        if a.day == 3:
            raise DailyLimit("Daily API request limit exceeded. Please try again tomorrow.")
        return _fake_response(a, b)

    jobs = [("26031", 45.6, -84.5, date(2025, 3, d), date(2025, 3, d)) for d in (1, 2, 3, 4)]
    fetched, cached, stopped = fetch_windows(jobs, fetch=limited, cache=tmp_path, pause=0)
    assert (fetched, cached) == (2, 0)
    assert "Daily" in stopped
    # Next day: only the two missing windows are fetched.
    fetched, cached, stopped = fetch_windows(
        jobs, fetch=lambda la, lo, a, b: _fake_response(a, b), cache=tmp_path, pause=0)
    assert (fetched, cached, stopped) == (2, 2, None)


def test_fetch_respects_own_daily_budget(tmp_path):
    jobs = [("26031", 45.6, -84.5, date(2025, 3, d), date(2025, 3, d)) for d in (1, 2, 3)]
    fetched, _, stopped = fetch_windows(jobs, fetch=lambda la, lo, a, b: _fake_response(a, b),
                                        cache=tmp_path, budget=2, pause=0)
    assert fetched == 2
    assert "budget" in stopped


def test_build_features_from_cache(tmp_path):
    jobs = [("26031", 45.6, -84.5, date(2025, 3, 29), date(2025, 3, 30))]
    fetch_windows(jobs, fetch=lambda la, lo, a, b: _fake_response(a, b), cache=tmp_path, pause=0)
    events = pd.DataFrame({"fips_code": ["26031", "26137"],
                           "start": pd.to_datetime(["2025-03-29 03:45", "2025-03-29 08:15"])})
    f = build_features(events, cache=tmp_path)
    assert f["fips_code"].tolist() == ["26031"]          # 26137 not fetched yet
    row = f.iloc[0]
    assert row["hours_found"] == 12
    assert row["ice_hours"] == 12 and row["rain_mm"] == 12
