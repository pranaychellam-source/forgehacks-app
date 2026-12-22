import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from src import live, plan
from src import weather as w
from src.export_model import SHAPES
from src.model import AFTER, BEFORE, NEVER_FEATURES, add_calendar, load_events, split
from src.runway_screen import result
from src.storm_replay import replay_model

NOW = datetime(2026, 12, 22, 20, 35, tzinfo=timezone.utc)


def forecast(day=NOW, seed=0, **changes):
    """A made-up Open-Meteo answer: yesterday to tomorrow, near freezing, with some rain."""
    rng = np.random.default_rng(seed)
    hours = pd.date_range((day - timedelta(days=1)).date(), periods=72, freq="h")
    hourly = {"time": [h.strftime("%Y-%m-%dT%H:%M") for h in hours],
              "temperature_2m": rng.uniform(-4, 3, 72).round(1).tolist(),
              "rain": rng.choice([0, 0.1, 1.3], 72).tolist(),
              "snowfall": rng.choice([0, 0.07], 72).tolist(),
              "wind_gusts_10m": rng.uniform(10, 90, 72).round(1).tolist()}
    return {"utc_offset_seconds": 0, "hourly_units": dict(live.UNITS), "hourly": {**hourly, **changes}}


def no_network(lat, lon):
    raise OSError("no network")


# ---------- same answers as the real model ----------

def test_export_gives_the_same_hours_as_the_real_model():
    events = load_events()
    past = split(events)[2]
    past = past[past["state"] == "Michigan"].reset_index(drop=True)
    assert len(past) >= 200
    counties = live.load_model()["counties"]
    ours = [live.predict_hours({**row, "usual_hours": counties[row["fips_code"]]["usual_hours"],
                                "customers": counties[row["fips_code"]]["customers"]})
            for row in past.to_dict("records")]
    real = replay_model(events).predict(past)
    np.testing.assert_allclose(ours, real, rtol=1e-9, atol=1e-9)


def test_export_covers_every_michigan_county_and_no_peak():
    model = live.load_model()
    assert set(model["counties"]) == {c["fips"] for c in json.loads(SHAPES.read_text())["counties"]}
    assert not NEVER_FEATURES & set(model["features"])
    assert live.MODEL_FILE.stat().st_size < 600_000


@pytest.mark.parametrize("minute", [0, 35])
def test_weather_features_follow_the_training_rules(minute):
    now = NOW.replace(minute=minute)
    data = forecast()
    before, after = w.event_hours(now.replace(tzinfo=None))
    hourly = w.hourly_frame(data)
    want = {**w.weather_features(hourly.loc[before], "_before"), **w.weather_features(hourly.loc[after], "_after")}
    got = live.weather_features(data, now)
    assert set(got) == set(BEFORE + AFTER)
    assert got["ice_hours_before"] > 0
    assert got == pytest.approx({k: want[k] for k in got})


def test_calendar_is_gmt_like_training(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(live, "predict_hours", lambda f: seen.update(f) or [1, 2, 3])
    evening = datetime(2026, 12, 31, 21, 10, tzinfo=timezone(timedelta(hours=-5)))   # Jan 1 in GMT
    live.estimate("26031", evening, lambda la, lo: forecast(datetime(2027, 1, 1)), tmp_path)
    want = add_calendar(pd.DataFrame({"start": [pd.Timestamp("2027-01-01 02:10")], "fips_code": ["26031"]})).iloc[0]
    assert all(seen[k] == want[k] for k in ("month", "hour", "weekday", "state_code"))
    assert (seen["month"], seen["hour"]) == (1, 2)


# ---------- an hour's cache, and never old or made-up numbers ----------

def test_uses_the_training_point_and_caches_for_an_hour(tmp_path):
    asked = []

    def fetch(lat, lon):
        asked.append((lat, lon))
        return forecast()

    first = live.estimate("26031", NOW, fetch, tmp_path)
    assert first["hours_low"] <= first["hours_typical"] <= first["hours_high"]
    later = live.estimate("26031", NOW + timedelta(minutes=59), fetch, tmp_path)
    assert len(asked) == 1 and later["fetched_at"] == first["fetched_at"] == "2026-12-22T20:35:00+00:00"
    live.estimate("26033", NOW, fetch, tmp_path)
    assert len(asked) == 2                      # each county has its own
    again = live.estimate("26031", NOW + timedelta(minutes=60), fetch, tmp_path)
    assert len(asked) == 3 and again["fetched_at"] == "2026-12-22T21:35:00+00:00"
    place = live.load_model()["counties"]["26031"]
    assert asked[0] == (place["lat"], place["lon"])


def test_old_weather_is_never_used_when_the_fetch_fails(tmp_path):
    live.estimate("26031", NOW, lambda la, lo: forecast(), tmp_path)
    with pytest.raises(live.ForecastError, match="no network"):
        live.estimate("26031", NOW + timedelta(hours=1), no_network, tmp_path)


def test_a_damaged_or_future_cache_file_is_ignored(tmp_path):
    for text in ("{", "[]", json.dumps({"fetched_at": (NOW + timedelta(hours=3)).isoformat(), "data": forecast()}),
                 json.dumps({"fetched_at": NOW.isoformat(), "data": {}})):
        (tmp_path / "26031.json").write_text(text)
        with pytest.raises(live.ForecastError):
            live.estimate("26031", NOW, no_network, tmp_path)


@pytest.mark.parametrize("data", [
    {}, None, forecast(rain=[None] * 72), forecast(rain=[float("nan")] * 72), forecast(snowfall=[0.0] * 10),
    forecast(NOW - timedelta(days=3)), {**forecast(), "utc_offset_seconds": -18000},
    {**forecast(), "hourly_units": {**live.UNITS, "wind_gusts_10m": "mp/h"}},
])
def test_incomplete_or_wrong_weather_gives_no_estimate_and_is_not_cached(data, tmp_path):
    with pytest.raises(live.ForecastError):
        live.estimate("26031", NOW, lambda la, lo: data, tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("fips", ["39001", "../26031", "", None, ["26031"]])
def test_unknown_county_is_refused_before_fetching(fips, tmp_path):
    with pytest.raises(ValueError, match="Unknown county"):
        live.estimate(fips, NOW, no_network, tmp_path)


def test_works_with_plain_python_only(tmp_path):
    # -S hides installed packages such as pandas and scikit-learn.
    (tmp_path / "f.json").write_text(json.dumps(forecast()))
    code = ("import json, sys, pathlib, datetime; from src import live, plan; d = pathlib.Path(sys.argv[1]);"
            "now = datetime.datetime.fromisoformat(sys.argv[2]);"
            "r = live.estimate('26031', now, lambda a, b: json.loads((d / 'f.json').read_text()), d / 'c');"
            "assert not {'pandas', 'numpy', 'sklearn'} & set(sys.modules); print(json.dumps(r))")
    r = subprocess.run([sys.executable, "-S", "-c", code, str(tmp_path), NOW.isoformat()],
                       cwd=live.ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == live.estimate("26031", NOW, lambda la, lo: forecast(), tmp_path / "d")


# ---------- the plan for today ----------

def test_weather_words_have_no_numbers_and_match_the_weather():
    f = live.weather_features(forecast(), NOW)
    words = live.weather_words(f)
    assert "freezing rain" in words and "below freezing" in words and not plan.DIGIT.search(words)
    calm = {k: 0 for k in f} | {"temp_min_c_after": 10, "temp_mean_c_after": 15}
    assert live.weather_words(calm).startswith("no rain")


@pytest.mark.parametrize("low,high", [(10, 40), (1, 40), (0, 2), (0, 91)])
def test_live_prompt_is_about_today_and_keeps_every_safety_rule(low, high):
    r = result("home_o2_everflo", "jackery_explorer_1000", low, high)
    p = plan.build_prompt(r, "Cheboygan", True, "snow")
    assert "plan for today" in p and "The power may still be on" in p and "snow" in p
    assert plan.MUST[r["status"]] in p and "Never suggest staying home" in p
    assert not plan.DIGIT.search(p)
    replay = plan.build_prompt(r, "Cheboygan")
    assert "today" not in replay and "may still be on" not in replay


def test_live_plan_still_comes_when_the_forecast_does_not(monkeypatch):
    def fail(*args):
        raise live.ForecastError("down")
    monkeypatch.setattr(live, "weather_now", fail)
    assert plan.today_words("26031") is None
    r = result("home_o2_everflo", "jackery_explorer_1000", 10, 40)
    assert "weather there" not in plan.build_prompt(r, "Cheboygan", True, None)
