import io
import zipfile

import numpy as np
import pandas as pd

from src import events
from src.events import county_events, find_events, iter_year, load_customers


def times(*hours):
    base = np.datetime64("2025-03-29T00:00")
    return np.array([base + np.timedelta64(int(h * 60), "m") for h in hours])


# County with 10,000 customers: start above 100 out, end under 10 out.
N = 10_000


def test_no_event_below_one_percent():
    assert county_events(times(0, 0.25, 0.5), [50, 100, 90], N) == []


def test_event_starts_above_one_percent_and_tracks_peak():
    ev = county_events(times(0, 0.25, 0.5, 0.75), [50, 101, 400, 20], N)
    assert len(ev) == 1
    start, end, peak = ev[0]
    assert start == times(0.25)[0]
    assert end == times(0.75)[0]
    assert peak == 400


def test_short_dip_under_point_one_percent_does_not_end_event():
    # Dips to 5 (under 0.1%) for 1.5 hours, then back up: still one event.
    ev = county_events(times(0, 1, 1.5, 2.5, 3), [500, 50, 5, 30, 20], N)
    assert len(ev) == 1
    assert ev[0][1] == times(3)[0]


def test_two_quiet_hours_end_event():
    # Last reading at/above 0.1% at hour 1, next at hour 3: event ends at hour 1.
    ev = county_events(times(0, 1, 3, 4), [500, 50, 300, 200], N)
    assert len(ev) == 2
    assert ev[0][1] == times(1)[0]
    assert ev[1][0] == times(3)[0]


def test_missing_readings_count_as_quiet():
    # Rows with 0 out are dropped from the data, so a gap means nobody out.
    ev = county_events(times(0, 2.5), [500, 500], N)
    assert len(ev) == 2


def test_after_event_ends_new_one_needs_one_percent_again():
    # After the quiet gap, 50 out (0.5%) is not enough to start a new event.
    ev = county_events(times(0, 3, 3.25), [500, 50, 60], N)
    assert len(ev) == 1


def test_find_events_table():
    df = pd.DataFrame({
        "fips_code": ["26031"] * 3 + ["99999"],
        "county": ["Cheboygan"] * 3 + ["Nowhere"],
        "state": ["Michigan"] * 3 + ["Nowhere"],
        "customers_out": [5000, 3000, 100, 9999],
        "run_start_time": pd.to_datetime(["2025-03-29 01:30", "2025-03-29 00:00",
                                          "2025-04-15 00:00", "2025-03-29 00:00"]),
    })
    customers = pd.Series({"26031": 24000})
    ev = find_events(df, customers)
    assert list(ev.columns) == ["fips_code", "county", "state", "start", "end",
                                "duration_hours", "peak_customers_out"]
    # Unknown county dropped; the 2.5-week gap from Mar 29 to Apr 15 ends the first event,
    # and 100 out (0.4%) on Apr 15 does not start a new one.
    assert len(ev) == 1
    row = ev.iloc[0]
    assert row["start"] == pd.Timestamp("2025-03-29 00:00")
    assert row["duration_hours"] == 1.5
    assert row["peak_customers_out"] == 5000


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
