import io
import zipfile

import numpy as np
import pandas as pd

from src import events
from src.events import (county_events, end_level, find_events, iter_year, load_customers,
                        major_events)


def times(*hours):
    base = np.datetime64("2025-03-29T00:00")
    return np.array([base + np.timedelta64(int(h * 60), "m") for h in hours])


# County with 100,000 customers: start above 1,000 out, end under 100 out (0.1%).
N = 100_000


def test_end_level_is_larger_of_share_and_floor():
    assert end_level(100_000) == 100
    assert end_level(10_000) == 25      # 0.1% is 10, floor of 25 wins


def test_no_event_below_one_percent():
    assert county_events(times(0, 0.25, 0.5), [500, 1000, 900], N) == []


def test_event_starts_above_one_percent_and_tracks_peak():
    ev = county_events(times(0, 0.25, 0.5, 0.75), [500, 1001, 4000, 200], N)
    assert len(ev) == 1
    start, end, peak, _ = ev[0]
    assert start == times(0.25)[0]
    assert end == times(0.75)[0]
    assert peak == 4000


def test_short_dip_under_end_level_does_not_end_event():
    # Dips to 50 (under 0.1%) for 1.5 hours, then back up: still one event.
    ev = county_events(times(0, 1, 1.5, 2.5, 3), [5000, 500, 50, 300, 200], N)
    assert len(ev) == 1
    assert ev[0][1] == times(3)[0]


def test_two_quiet_hours_end_event():
    # Last reading at/above the end level at hour 1, next at hour 3: event ends at hour 1.
    ev = county_events(times(0, 1, 3, 4), [5000, 500, 3000, 2000], N)
    assert len(ev) == 2
    assert ev[0][1] == times(1)[0]
    assert ev[1][0] == times(3)[0]


def test_floor_of_25_customers_ends_event_in_small_county():
    # 2,000 customers: 0.1% is 2, but under 25 out counts as quiet. A trickle of 20 out
    # for days does not keep the event open.
    ev = county_events(times(0, 1, 2, 50, 100), [300, 30, 20, 20, 20], 2_000)
    assert ev == [(times(0)[0], times(1)[0], 300, times(1)[0])]


def test_missing_readings_count_as_quiet():
    # Rows with 0 out are dropped from the data, so a gap means nobody out.
    ev = county_events(times(0, 2.5), [5000, 5000], N)
    assert len(ev) == 2


def test_after_event_ends_new_one_needs_one_percent_again():
    ev = county_events(times(0, 3, 3.25), [5000, 500, 600], N)
    assert len(ev) == 1


def _rows(fips, county, out_times):
    return pd.DataFrame({
        "fips_code": fips, "county": county, "state": "Michigan",
        "customers_out": [o for o, _ in out_times],
        "run_start_time": pd.to_datetime([t for _, t in out_times]),
    })


def test_find_events_table():
    df = pd.concat([
        _rows("26031", "Cheboygan", [(5000, "2025-03-29 01:30"), (3000, "2025-03-29 00:00"),
                                     (100, "2025-04-15 00:00")]),
        _rows("99999", "Nowhere", [(9999, "2025-03-29 00:00")]),
    ])
    customers = pd.Series({"26031": 24000})
    ev = find_events(df, customers)
    assert list(ev.columns) == ["fips_code", "county", "state", "start", "end",
                                "duration_hours", "hours_to_90", "peak_customers_out",
                                "customers", "censored", "start_censored"]
    # Unknown county dropped; 100 out (0.4%) on Apr 15 does not start a new event.
    assert len(ev) == 1
    row = ev.iloc[0]
    assert row["start"] == pd.Timestamp("2025-03-29 00:00")
    assert row["duration_hours"] == 1.5
    assert row["peak_customers_out"] == 5000
    assert row["customers"] == 24000
    assert not row["censored"]
    assert not row["start_censored"]
    # Never fell to 10% of the peak in a kept reading, so hours_to_90 is the full duration.
    assert row["hours_to_90"] == 1.5


def test_events_running_into_end_of_data_are_censored():
    df = pd.concat([
        # Still out at 23:45 on the last day of the 2022 file: censored.
        _rows("00001", "A", [(5000, "2022-12-31 20:00"), (5000, "2022-12-31 23:45")]),
        # Ended at 21:00, more than 2 hours before the file ends: not censored.
        _rows("00002", "B", [(5000, "2022-12-31 20:00"), (5000, "2022-12-31 21:00")]),
        # Ended 1 hour before the end of the 2025 data: censored, as it could still go on.
        _rows("00003", "C", [(5000, "2025-12-31 22:45")]),
    ])
    customers = pd.Series({"00001": N, "00002": N, "00003": N})
    ev = find_events(df, customers, data_ends=["2022-12-31 23:45", "2025-12-31 23:45"])
    assert dict(zip(ev["fips_code"], ev["censored"])) == {
        "00001": True, "00002": False, "00003": True}


def test_events_starting_at_start_of_data_are_start_censored():
    df = pd.concat([
        # Already out when the 2024 file begins: start_censored.
        _rows("00001", "A", [(5000, "2024-01-01 00:00"), (5000, "2024-01-01 03:00")]),
        # Starts 1h45 into the file: still inside the 2-hour window.
        _rows("00002", "B", [(5000, "2024-01-01 01:45")]),
        # Starts 2 hours in: fine.
        _rows("00003", "C", [(5000, "2024-01-01 02:00")]),
    ])
    customers = pd.Series({"00001": N, "00002": N, "00003": N})
    ev = find_events(df, customers, data_starts=["2024-01-01 00:00"])
    flags = ev.groupby("fips_code")["start_censored"].first().to_dict()
    assert flags == {"00001": True, "00002": True, "00003": False}


def test_hours_to_90_is_first_reading_at_or_under_ten_percent_of_peak():
    # Peak 10,000 at hour 1; 2,000 at hour 2 (20%); 1,000 at hour 3 (10%); tail to hour 5.
    ev = county_events(times(0, 1, 2, 3, 4, 5), [2000, 10000, 2000, 1000, 500, 200], N)
    assert len(ev) == 1
    start, end, peak, t90 = ev[0]
    assert peak == 10000
    assert t90 == times(3)[0]
    assert end == times(5)[0]


def test_hours_to_90_restarts_after_a_new_peak():
    # Falls to 10% of the first peak, then a bigger second wave: measured from the new peak.
    ev = county_events(times(0, 1, 1.5, 2, 3, 3.5), [5000, 400, 8000, 6000, 800, 300], N)
    assert len(ev) == 1
    assert ev[0][3] == times(3)[0]


def test_major_events_filter():
    ev = pd.DataFrame({
        "fips_code": ["a", "b", "c", "d", "e"],
        "peak_customers_out": [5000, 999, 1000, 300, 5000],
        "customers": [100_000, 100_000, 1_000_000, 5_000, 100_000],
        "censored": [False, False, False, False, True],
        "start_censored": [False, False, False, True, False],
    })
    # a: 5% of customers; b: neither; c: 1,000 out; d: start_censored; e: censored.
    assert major_events(ev)["fips_code"].tolist() == ["a", "c"]


def _csv(text):
    return lambda: io.BytesIO(text.encode())


def test_iter_year_renames_sum_and_drops_zero_rows():
    old = _csv("fips_code,county,state,sum,run_start_time\n"
               "1001,Autauga,Alabama,0,2014-11-01 04:00:00\n"
               "1001,Autauga,Alabama,7,2014-11-01 04:15:00\n")
    df = pd.concat(iter_year(old))
    assert list(df.columns) == events.COLUMNS
    assert df["customers_out"].tolist() == [7]
    assert df["fips_code"].tolist() == ["01001"]


def test_iter_year_reads_customers_out_column():
    new = _csv("fips_code,county,state,customers_out,run_start_time\n"
               "26031,Cheboygan,Michigan,12,2025-03-29 00:00:00\n")
    df = pd.concat(iter_year(new))
    assert df["customers_out"].tolist() == [12]


def test_load_customers_from_2024_zip(tmp_path):
    with zipfile.ZipFile(tmp_path / "eaglei_outages_2024.zip", "w") as z:
        z.writestr("eaglei_outages_2024.csv",
                   "fips_code,county,state,customers_out,run_start_time,total_customers\n"
                   "26031,Cheboygan,Michigan,2,2024-01-01 00:00:00,23978\n"
                   "26031,Cheboygan,Michigan,3,2024-01-01 00:15:00,23978\n"
                   "1001,Autauga,Alabama,2,2024-01-01 00:00:00,29666\n")
    cust = load_customers(tmp_path)
    assert cust.to_dict() == {"26031": 23978, "01001": 29666}


def test_gaps_ignores_joins_where_one_file_runs_into_the_next():
    t = pd.Timestamp
    spans = [(t("2021-01-01"), t("2021-12-31")), (t("2022-01-01"), t("2022-12-31 23:45")),
             (t("2023-01-01"), t("2023-12-31 23:45"))]
    assert events.gaps(spans) == ([t("2021-01-01"), t("2022-01-01")],
                                  [t("2021-12-31"), t("2023-12-31 23:45")])


def test_a_plain_yearly_file_is_used_before_the_old_zip(tmp_path):
    with zipfile.ZipFile(tmp_path / "eaglei_outages.zip", "w") as z:
        for y in (2021, 2022):
            z.writestr(f"eaglei_outages/eaglei_outages_{y}.csv", "old")
    (tmp_path / "eaglei_outages_2022.csv").write_text("new")
    got = {y: opener().read() for y, opener in events.year_sources(tmp_path)}
    assert got == {2021: b"old", 2022: b"new"}
