import json

import pandas as pd
import pytest

from src import county_predictions as cp
from src import storm_replay as sr
from src.model import AFTER, BEFORE, load_events


@pytest.fixture(scope="module")
def events():
    return load_events()


@pytest.fixture(scope="module")
def published():
    return json.loads(cp.OUT.read_text())


def test_picks_the_longest_outage_per_michigan_county_in_the_storm_days():
    ev = pd.DataFrame([("26001", "Michigan", "2025-03-28 00:00", 5.0),
                       ("26001", "Michigan", "2025-03-31 23:45", 9.0),
                       ("26001", "Michigan", "2025-04-01 00:00", 99.0),
                       ("26003", "Michigan", "2025-03-27 23:45", 99.0),
                       ("39001", "Ohio", "2025-03-29 00:00", 99.0)],
                      columns=["fips_code", "state", "start", "duration_hours"])
    ev["start"] = pd.to_datetime(ev["start"])
    got = sr.storm_outages(ev)
    assert list(zip(got["fips_code"], got["duration_hours"])) == [("26001", 9.0)]


def test_model_never_saw_the_storm(events):
    model = sr.replay_model(events)
    assert set(model.past["year"]) == set(range(2014, 2023))
    row = next(r for r in sr.replay_rows(sr.storm_outages(events), model) if r["fips"] == "26031")
    assert row["hours_low"] <= row["hours_typical"] <= row["hours_high"] < row["hours_actual"]


def test_published_file_is_the_replay_with_real_lengths(events, published):
    assert published["is_sample"] is False and published["past_storm"] == sr.PAST_STORM
    storm = sr.storm_outages(events).set_index("fips_code")["duration_hours"]
    assert {r["fips"]: r["hours_actual"] for r in published["counties"]} == storm.to_dict()
    assert storm["26031"] == 565.75     # Cheboygan
    over = sum(r["hours_actual"] > r["hours_high"] for r in published["counties"])
    assert f"In {over} of these {len(storm)} counties" in published["note"]


def test_day_in_is_hours_left_for_counties_still_out_after_a_day(published):
    for r in published["counties"]:
        assert ("day_in" in r) == (r["hours_actual"] > 24)
        if "day_in" in r:
            assert r["day_in"]["hours_actual"] == r["hours_actual"] - 24
            assert r["day_in"]["county_out"] <= r["day_in"]["state_out"]


def test_day_in_reads_the_checkin_at_24_hours():
    outages = pd.DataFrame({"fips_code": ["26031"], "start": [pd.Timestamp("2025-03-29 03:45")]})
    moment = {"fips_code": "26031", "start": outages["start"][0], "customers": 23978, "out_now": 0.5, "state_out": 0.02,
              "lat": 45.5, "lon": -84.5, "month": 3, "hour": 3, "weekday": 6, **{c: 0.0 for c in BEFORE + AFTER}}
    checkins = pd.DataFrame([{**moment, "hours_so_far": 24, "hours_left": 100.0}, {**moment, "hours_so_far": 12, "hours_left": 112.0}])
    [row] = sr.add_day_in([{"fips": "26031"}], outages, checkins)
    assert (row["day_in"]["hours_actual"], row["day_in"]["county_out"]) == (100.0, 11989)


def test_real_lengths_need_a_past_storm_label(tmp_path):
    row = {"fips": "26001", "hours_low": 1, "hours_typical": 2, "hours_high": 3, "hours_actual": 4}
    with pytest.raises(ValueError, match="past_storm"):
        cp.write_predictions([row], False, "n", tmp_path / "p.json")
    assert not (tmp_path / "p.json").exists()
    assert cp.write_predictions([row], False, "n", tmp_path / "p.json", "March")["past_storm"] == "March"
