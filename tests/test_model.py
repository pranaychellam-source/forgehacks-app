import numpy as np
import pandas as pd
import pytest

from src import model as m

FAST = {"max_leaf_nodes": 4, "min_samples_leaf": 10, "learning_rate": 0.2, "max_iter": 15}


def fake_events(n=600, seed=0):
    """Outages that last longer when gusts are high, in two counties of two states."""
    rng = np.random.default_rng(seed)
    df = pd.DataFrame({
        "fips_code": rng.choice(["26031", "39001"], n),
        "start": pd.Timestamp("2014-01-01") + pd.to_timedelta(rng.integers(0, 12 * 365, n), "D"),
        "customers": 20_000, "peak_customers_out": rng.integers(1000, 9000, n)})
    df["state"] = df["fips_code"].map({"26031": "Michigan", "39001": "Ohio"})
    for c in m.BEFORE + m.AFTER:
        df[c] = rng.uniform(0, 100, n)
    df["duration_hours"] = df["gust_max_kmh_before"] / 4 + rng.exponential(5, n)
    df["hours_to_90"] = df["duration_hours"] / 2
    return m.add_calendar(df)


def test_split_keeps_years_apart():
    df = pd.DataFrame({"year": [2014, 2021, 2022, 2023, 2024, 2025]})
    train, adjust, test = m.split(df)
    assert list(train["year"]) == [2014, 2021, 2022]
    assert list(adjust["year"]) == [2023]
    assert list(test["year"]) == [2024, 2025]


def test_peak_and_outcomes_are_never_features():
    assert not m.NEVER_FEATURES & set(m.FEATURES)
    with pytest.raises(ValueError, match="peak_customers_out"):
        m.RangeModel("duration_hours", m.FEATURES + ["peak_customers_out"])


def test_prediction_ignores_peak_and_true_length():
    df = fake_events()
    f = m.RangeModel("duration_hours", settings=FAST).fit(df)
    changed = df.assign(peak_customers_out=1, duration_hours=999.0, hours_to_90=999.0)
    assert np.array_equal(f.predict(df), f.predict(changed))


def test_usual_uses_county_median_or_state_when_too_few():
    past = pd.DataFrame({"fips_code": ["26031"] * 10 + ["26033"] * 2, "state": "Michigan",
                         "duration_hours": [4.0] * 10 + [100.0] * 2})
    rows = pd.DataFrame({"fips_code": ["26031", "26033", "26999"], "state": "Michigan"})
    assert list(m.usual(past, "duration_hours", rows)) == [4.0, 4.0, 4.0]


def test_training_usual_leaves_out_the_rows_own_year():
    train = pd.DataFrame({"fips_code": "26031", "state": "Michigan",
                          "year": [2014] * 10 + [2015] * 10,
                          "duration_hours": [1.0] * 10 + [50.0] * 10})
    assert list(m.usual_for_training(train, "duration_hours")) == [50.0] * 10 + [1.0] * 10


def test_side_shift_leaves_about_a_tenth_beyond():
    s = np.random.default_rng(0).normal(size=1000)
    assert np.mean(s > m.side_shift(s)) == pytest.approx(0.1, abs=0.002)
    assert m.side_shift(np.array([1.0, 2.0])) == 2.0     # too few to go past the largest


def test_adjusted_range_is_ordered_not_negative_and_moves_the_right_way():
    edges = np.log1p(np.array([[5.0, 3.0, 10.0], [0.1, 1.0, 2.0]]))
    plain, wider = m.adjust(edges, (0, 0)), m.adjust(edges, (0.5, 0.5))
    assert (np.diff(wider, axis=1) >= 0).all() and (wider >= 0).all()
    assert (np.diff(plain, axis=1) >= 0).all()
    assert (wider[:, 0] <= plain[:, 0]).all() and (wider[:, 2] >= plain[:, 2]).all()


def test_range_covers_about_80_percent_of_the_adjustment_year():
    df = fake_events(1500)
    train, rest = df[:900].reset_index(drop=True), df[900:].reset_index(drop=True)
    f = m.RangeModel("duration_hours", settings=FAST).fit(train).adjust_range(rest)
    s = m.scores(rest["duration_hours"], f.predict(rest))
    assert s["in range"] == pytest.approx(0.8, abs=0.02)


def test_model_learns_that_wind_means_longer():
    f = m.RangeModel("duration_hours", settings=FAST).fit(fake_events())
    row = fake_events(1)
    calm, windy = (f.predict(row.assign(gust_max_kmh_before=g))[0, 1] for g in (5, 95))
    assert windy > calm + 5


def test_still_out_keeps_only_longer_outages_and_counts_hours_left():
    df = pd.DataFrame({"duration_hours": [2.0, 6.0, 6.25, 30.0]})
    assert list(m.still_out(df, 6)["hours_left"]) == [0.25, 24.0]


def test_scores():
    s = m.scores([1, 10, 30], np.array([[2, 3, 4], [5, 8, 12], [5, 10, 20]]))
    assert s["typical miss (h)"] == 2 and s["average miss (h)"] == 8
    assert s["under low"] == s["in range"] == s["over high"] == pytest.approx(1 / 3)
    assert s["middle too short"] == pytest.approx(2 / 3)


def test_score_table_reports_over_24_hours_separately_by_full_length():
    test = pd.DataFrame({"duration_hours": [2.0, 30.0], "hours_left": [1.0, 6.0]})
    t = m.score_table(test, "hours_left", {"model": np.ones((2, 3))})
    assert list(t["group"]) == ["all", "over 24 h"] and list(t["events"]) == [2, 1]


def test_improvement_sign_and_interval():
    test = pd.DataFrame({"start": pd.date_range("2024-01-01", periods=20), "y": 10.0})
    good, bad = np.full((20, 3), 9.0), np.full((20, 3), 5.0)
    assert m.improvement(test, "y", good, bad) == (4.0, 4.0, 4.0)


def test_long_warning():
    test = pd.DataFrame({"duration_hours": [30.0, 40.0, 5.0, 5.0]})
    pred = np.array([[0, 1, 25], [0, 1, 10], [0, 1, 30], [0, 1, 3]], float)
    assert m.long_warning(test, pred) == (0.5, 0.5, 0.5)


def test_real_data_joins_and_ice_storm_is_only_in_the_test_years():
    df = m.load_events()
    major = pd.read_parquet(m.MAJOR)
    assert len(df) == major["state"].isin(m.STATES).sum()
    train, adjust, test = m.split(df)
    storm = m.ice_storm(test)
    assert sorted(storm["county"]) == sorted(m.ICE_STORM)
    assert (storm["duration_hours"] > 14 * 24).all()
    assert m.ice_storm(train).empty and m.ice_storm(adjust).empty
