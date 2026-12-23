import numpy as np
import pandas as pd
import pytest

from src import checkin_model as m
from src import checkins as c


def readings(*rows):
    return pd.DataFrame(rows, columns=["fips_code", "run_start_time", "customers_out"]).assign(
        run_start_time=lambda d: pd.to_datetime(d["run_start_time"]))


def outage(hours=7.0, start="2025-03-29 04:20", fips="26031"):
    return pd.DataFrame({"fips_code": [fips], "state": "Michigan", "start": [pd.Timestamp(start)],
                         "duration_hours": [hours], "customers": [1000]})


def test_moments_only_while_the_power_is_still_out():
    d = c.moments(outage(7.0))
    assert list(d["hours_so_far"]) == [0, 1, 2, 3, 6]
    assert list(d["hours_left"]) == [7, 6, 5, 4, 1]
    assert list(c.moments(outage(0.0))["hours_so_far"]) == [0]


def test_out_now_is_the_latest_reading_and_never_a_later_one():
    r = readings(("26031", "2025-03-29 04:15", 100), ("26031", "2025-03-29 04:30", 900),
                 ("26033", "2025-03-29 04:20", 500))
    d = c.add_out_now(c.moments(outage(7.0), hours=(0,)), r)
    assert list(d["out_now"]) == [0.1]


def test_a_moment_without_a_fresh_reading_is_dropped():
    r = readings(("26031", "2025-03-29 04:00", 100))
    assert c.add_out_now(c.moments(outage(7.0), hours=(0,)), r).empty


def test_state_out_uses_the_last_full_hour():
    r = readings(("26031", "2025-03-29 03:00", 700), ("26031", "2025-03-29 03:45", 100),
                 ("26033", "2025-03-29 03:15", 200), ("26031", "2025-03-29 04:15", 999),
                 ("39001", "2025-03-29 03:45", 999))
    totals = c.state_totals(r, pd.Series({"26031": 1000, "26033": 2000, "39001": 5000}))
    d = c.add_state_out(c.moments(outage(7.0), hours=(0, 6)), totals)
    assert list(d["state_out"]) == [pytest.approx(300 / 3000), 0.0]


def fake_checkins(n=900, seed=0):
    """Outages that last longer when more of the county is out."""
    rng = np.random.default_rng(seed)
    d = pd.DataFrame({"fips_code": rng.choice(["26031", "39001"], n), "customers": 1000,
                      "start": pd.Timestamp("2014-01-01") + pd.to_timedelta(rng.integers(0, 3200, n), "D"),
                      "out": rng.uniform(0, 1, n)})
    d["state"] = d["fips_code"].map({"26031": "Michigan", "39001": "Ohio"})
    d["duration_hours"] = 60 * d["out"] + rng.exponential(3, n)
    d = c.moments(d, hours=(0, 3, 12, 48))
    d = c.add_clock(d.assign(out_now=d["out"], state_out=0.1, lat=45.0, lon=-84.0))
    for col in m.BEFORE + m.AFTER:
        d[col] = 0.0
    return d


FAST = {"max_leaf_nodes": 8, "min_samples_leaf": 10, "learning_rate": 0.2, "max_iter": 40}


def test_model_learns_that_more_customers_out_means_longer():
    d = fake_checkins()
    f = m.CheckinModel(settings=FAST).fit(d).adjust_range(d)
    row = d[d["hours_so_far"] == 3].head(1)
    few, many = (f.predict(row.assign(out_now=x))[0] for x in (0.1, 0.9))
    assert many[1] > few[1] + 20
    p = f.predict(d)
    assert (np.diff(p, axis=1) >= 0).all() and (p >= 0).all()
    s = m.scores(d["hours_left"], p)
    assert 0.75 < s["in range"] < 0.88


def test_answers_are_never_inputs():
    for name in ("hours_left", "duration_hours", "peak_customers_out", "end"):
        assert name not in m.FEATURES
        with pytest.raises(ValueError, match=name):
            m.CheckinModel(m.FEATURES + [name])


def test_prediction_ignores_the_answer():
    d = fake_checkins()
    f = m.CheckinModel(settings=FAST).fit(d)
    assert np.array_equal(f.predict(d), f.predict(d.assign(hours_left=1.0, duration_hours=1.0)))


def test_stages():
    assert list(m.stage([0, 2, 3, 11, 12, 47, 48, 300])) == [0, 0, 1, 1, 2, 2, 3, 3]


def test_years_do_not_overlap():
    years = [set(y) for y in (m.TRAIN_YEARS, m.ADJUST_YEARS, m.TEST_YEARS)]
    assert not (years[0] & years[1] or years[0] & years[2] or years[1] & years[2])


def test_total_over_counts_the_hours_so_far():
    rows = pd.DataFrame({"hours_so_far": [0, 12]})
    assert list(m.total_over(rows, np.array([[0, 1, 13], [0, 1, 13]]))) == [False, True]


def test_the_saved_table_is_smaller_but_nothing_is_lost():
    events = pd.concat([outage(30.25), outage(5.0, "2025-03-28 01:05", "26137")], ignore_index=True)
    events["county"] = ["Cheboygan", "Otsego"]
    d = c.add_clock(c.moments(events))
    d["out_now"] = np.arange(1, len(d) + 1) / d["customers"]
    d["state_out"] = 0.1 / 3
    d = d.sort_values(c.ORDER).reset_index(drop=True)
    small = c.pack(d)
    assert not {"hours_left", "duration_hours", "out_now"} & set(small.columns)
    back = c.unpack(small, events)
    pd.testing.assert_frame_equal(back[d.columns], d, check_exact=True)
    with pytest.raises(ValueError, match="do not match"):
        c.unpack(small, events[:1])


def test_the_committed_table_has_every_storm_check_in():
    d = c.load()
    assert len(d) == 1_175_283
    day_in = d[(d["fips_code"] == "26031") & (d["hours_so_far"] == 24) & (d["start"].dt.date.astype(str) == "2025-03-29")]
    row = day_in.sort_values("duration_hours").iloc[-1]
    assert (round(row["out_now"] * row["customers"]), row["hours_left"]) == (12204, 541.75)
