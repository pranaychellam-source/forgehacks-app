"""Turn EAGLE-I county outage snapshots into outage events.

EAGLE-I reports, every 15 minutes, how many customers are without power in each US county.
An outage event in one county:
  - starts at the first reading where customers out is above 1% of the county's customers
    (and at or above the end level below);
  - ends once customers out stays under the end level for 2 hours: the larger of 0.1% of
    the county's customers or 25 customers. That is, the next reading at or above the end
    level comes 2 hours or more after the last one (or never comes).
The event's end time is its last reading at or above the end level.

hours_to_90: hours from the start to the first reading after the peak with customers out at
10% of the peak or less (90% restored). Only actual readings count, since the data has
collection gaps; if 10% of the peak is below the end level, so that no such reading is kept,
the event's end is used.

An event is "censored" when it is still going where the data stops, so its true end is unknown.
It is "start_censored" when it starts in the first 2 hours after a gap, so it may have begun
earlier. The 2014 to 2021 files each miss their last day; from 2022 on, one file runs straight
into the next, so New Year is not a gap there. Both are kept in events.parquet, flagged, and left
out of major_events.parquet, the table the model trains on.

Major events: not censored or start_censored, and peaked at 5% or more of the county's customers or at
1,000 or more customers out.

Customer count per county: `total_customers` from the 2024 file, used for every year.

Run:  python -m src.events
Reads data/raw/ (from python -m src.download), writes data/processed/events.parquet and
data/processed/major_events.parquet, and keeps the readings at or above the end level in
data/cache/readings.parquet (not committed) for src/checkins.py.
"""

import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

RAW = Path("data/raw")
OUT = Path("data/processed/events.parquet")
OUT_MAJOR = Path("data/processed/major_events.parquet")
OUT_READINGS = Path("data/cache/readings.parquet")

START_SHARE = 0.01     # event starts above 1% of customers out
END_SHARE = 0.001      # event ends once under the larger of 0.1% of customers ...
END_MIN = 25           # ... or 25 customers ...
END_QUIET = pd.Timedelta(hours=2)   # ... for 2 hours

MAJOR_SHARE = 0.05     # major: peak at or above 5% of customers ...
MAJOR_MIN = 1000       # ... or at or above 1,000 customers out
RESTORED_SHARE = 0.10  # hours_to_90: until customers out is at 10% of the peak or less
EDGE = pd.Timedelta(hours=2)        # censoring window at the start and end of each stretch of data
STEP = pd.Timedelta(minutes=15)     # time between readings

CHUNK_ROWS = 2_000_000
COLUMNS = ["fips_code", "county", "state", "customers_out", "run_start_time"]


def year_sources(raw=RAW):
    """(year, opener) for each yearly file. Uses eaglei_outages_<year>.csv, as src/download.py saves
    them. For a year without one, it looks in the zips the data was first published in."""
    plain = {y: raw / f"eaglei_outages_{y}.csv" for y in range(2014, 2026)}
    sources = [(y, lambda p=p: open(p, "rb")) for y, p in plain.items() if p.exists()]
    found = {y for y, _ in sources}
    return sorted(sources + [z for z in zipped_sources(raw) if z[0] not in found],
                  key=lambda x: x[0])


def zipped_sources(raw):
    """2014-2022 are inside one zip (its 2022 stops on November 12), and 2024 is zipped."""
    sources = []
    multi = raw / "eaglei_outages.zip"
    if multi.exists():
        names = zipfile.ZipFile(multi).namelist()
        for year in range(2014, 2023):
            member = f"eaglei_outages/eaglei_outages_{year}.csv"
            if member in names:
                sources.append((year, lambda m=member: zipfile.ZipFile(multi).open(m)))
    z24 = raw / "eaglei_outages_2024.zip"
    if z24.exists():
        sources.append((2024, lambda: zipfile.ZipFile(z24).open("eaglei_outages_2024.csv")))
    return sources


def gaps(spans):
    """spans: (first, last) reading of each file, in order. Returns (starts, ends) of the unbroken
    stretches of data, leaving out the joins where one file runs straight into the next."""
    starts, ends = [spans[0][0]], []
    for (_, last), (first, _) in zip(spans, spans[1:]):
        if first - last > STEP:
            ends.append(last)
            starts.append(first)
    return starts, [*ends, spans[-1][1]]


def iter_year(opener, extra_cols=()):
    """Yield cleaned chunks of one year: columns COLUMNS (+extra), customers_out > 0."""
    with opener() as f:
        header = pd.read_csv(f, nrows=0).columns
    out_col = "sum" if "sum" in header else "customers_out"
    usecols = ["fips_code", "county", "state", out_col, "run_start_time", *extra_cols]
    with opener() as f:
        for chunk in pd.read_csv(f, usecols=usecols, dtype={"fips_code": str},
                                 chunksize=CHUNK_ROWS):
            chunk = chunk.rename(columns={out_col: "customers_out"})
            chunk = chunk[chunk["customers_out"] > 0]
            chunk["fips_code"] = chunk["fips_code"].str.zfill(5)
            yield chunk


def load_customers(raw=RAW):
    """Customers per county (fips_code -> total_customers) from the 2024 file."""
    opener = dict(year_sources(raw))[2024]
    parts = []
    with opener() as f:
        for chunk in pd.read_csv(f, usecols=["fips_code", "total_customers"],
                                 dtype={"fips_code": str}, chunksize=CHUNK_ROWS):
            parts.append(chunk.dropna().drop_duplicates("fips_code"))
    cust = pd.concat(parts).drop_duplicates("fips_code", keep="last")
    cust["fips_code"] = cust["fips_code"].str.zfill(5)
    cust = cust[cust["total_customers"] > 0]
    return cust.set_index("fips_code")["total_customers"]


def end_level(customers):
    """Customers out below which a county counts as quiet."""
    return np.maximum(END_SHARE * customers, END_MIN)


def county_events(times, out, customers):
    """Find events in one county.

    times: sorted datetime64 array; out: customers out at each time (readings missing from
    the data count as zero, since rows with 0 out are dropped); customers: county customers.
    Returns a list of (start, end, peak, time_90): time_90 is the first reading after the
    peak at or under 10% of the peak, or the end if there is none.
    """
    start_level = START_SHARE * customers
    quiet_below = end_level(customers)
    quiet = np.timedelta64(END_QUIET)
    events = []
    in_event = False
    for t, v in zip(times, out):
        if v < quiet_below:
            continue                      # under the end level: counts as quiet
        if in_event and t - last_high >= quiet:
            events.append((start, last_high, peak, t90 if t90 is not None else last_high))
            in_event = False
        if in_event:
            last_high = t
            if v > peak:
                peak, t90 = v, None       # new peak: restoration clock starts again
            elif t90 is None and v <= RESTORED_SHARE * peak:
                t90 = t
        elif v > start_level:
            in_event, start, last_high, peak, t90 = True, t, t, v, None
    if in_event:
        events.append((start, last_high, peak, t90 if t90 is not None else last_high))
    return events


def find_events(df, customers, data_ends=(), data_starts=()):
    """df: rows with fips_code, county, state, customers_out, run_start_time (any order).
    customers: Series fips_code -> total_customers.
    data_ends / data_starts: the last / first timestamp of each data file. An event ending
    less than 2 hours before an end is censored; one starting less than 2 hours after a
    start is start_censored. Returns the events table."""
    df = df[df["fips_code"].isin(customers.index)]
    df = df.sort_values(["fips_code", "run_start_time"])
    rows = []
    for fips, g in df.groupby("fips_code", sort=False):
        found = county_events(g["run_start_time"].to_numpy(), g["customers_out"].to_numpy(),
                              customers[fips])
        county, state = g["county"].iloc[-1], g["state"].iloc[-1]
        for start, end, peak, t90 in found:
            rows.append((fips, county, state, start, end, peak, t90))
    ev = pd.DataFrame(rows, columns=["fips_code", "county", "state", "start", "end",
                                     "peak_customers_out", "time_90"])
    ev["start"] = pd.to_datetime(ev["start"])
    ev["end"] = pd.to_datetime(ev["end"])
    ev["duration_hours"] = (ev["end"] - ev["start"]).dt.total_seconds() / 3600
    ev["hours_to_90"] = (pd.to_datetime(ev["time_90"]) - ev["start"]).dt.total_seconds() / 3600
    ev["peak_customers_out"] = ev["peak_customers_out"].astype("int64")
    ev["customers"] = ev["fips_code"].map(customers).astype("int64")
    ev["censored"] = False
    for data_end in data_ends:
        data_end = pd.Timestamp(data_end)
        ev["censored"] |= (ev["end"] > data_end - EDGE) & (ev["end"] <= data_end)
    ev["start_censored"] = False
    for data_start in data_starts:
        data_start = pd.Timestamp(data_start)
        ev["start_censored"] |= (ev["start"] >= data_start) & (ev["start"] < data_start + EDGE)
    return ev[["fips_code", "county", "state", "start", "end", "duration_hours",
               "hours_to_90", "peak_customers_out", "customers", "censored",
               "start_censored"]]


def major_events(events):
    """Events the model trains on: not censored or start_censored, and peaked at 5% or more of the county's
    customers or at 1,000 or more customers out."""
    big = ((events["peak_customers_out"] >= MAJOR_SHARE * events["customers"])
           | (events["peak_customers_out"] >= MAJOR_MIN))
    return events[big & ~events["censored"] & ~events["start_censored"]].reset_index(drop=True)


def main():
    print("Reading customer counts from the 2024 file...")
    customers = load_customers()
    print(f"  {len(customers)} counties")

    kept = []
    spans = []
    dropped_counties = set()
    for year, opener in year_sources():
        n_pos = n_kept = 0
        first = last = None
        for chunk in iter_year(opener):
            n_pos += len(chunk)
            stamps = pd.to_datetime(chunk["run_start_time"])
            last = stamps.max() if last is None else max(last, stamps.max())
            first = stamps.min() if first is None else min(first, stamps.min())
            known = chunk["fips_code"].isin(customers.index)
            dropped_counties.update(chunk.loc[~known, "fips_code"].unique())
            chunk = chunk[known]
            # Readings under the end level never affect an event: drop them to save memory.
            chunk = chunk[chunk["customers_out"] >= end_level(chunk["fips_code"].map(customers))]
            chunk["run_start_time"] = pd.to_datetime(chunk["run_start_time"])
            chunk["customers_out"] = chunk["customers_out"].astype("int64")
            n_kept += len(chunk)
            kept.append(chunk)
        spans.append((first, last))
        print(f"  {year}: {n_pos:,} rows with customers out > 0, {n_kept:,} at or above "
              f"the end level; data {first} to {last}")

    if dropped_counties:
        print(f"  {len(dropped_counties)} county codes not in the 2024 file were skipped")

    # All years together, so an event running over New Year is not cut in two.
    readings = pd.concat(kept, ignore_index=True)
    data_starts, data_ends = gaps(spans)
    events = find_events(readings, customers, data_ends, data_starts)
    major = major_events(events)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT_READINGS.parent.mkdir(parents=True, exist_ok=True)
    readings[["fips_code", "run_start_time", "customers_out"]].to_parquet(OUT_READINGS, index=False)
    events.to_parquet(OUT, index=False)
    major.to_parquet(OUT_MAJOR, index=False)
    print(f"\nWrote {len(events):,} events to {OUT} ({events['censored'].sum():,} censored, "
          f"{events['start_censored'].sum():,} start_censored)")
    print(f"Wrote {len(major):,} major events to {OUT_MAJOR}")

    print("\nMajor events per year (by start):")
    print(major.groupby(major["start"].dt.year).size().to_string())

    pd.set_option("display.width", 200)
    show = ["county", "state", "start", "end", "duration_hours", "hours_to_90",
            "peak_customers_out", "customers"]
    print("\n10 longest major events:")
    print(major.nlargest(10, "duration_hours")[show]
          .round({"duration_hours": 1, "hours_to_90": 1}).to_string(index=False))

    # Most events are short, so always look at the long ones (over 24 hours) separately.
    for label, part in [("all", major), ("over 24 hours", major[major["duration_hours"] > 24])]:
        print(f"\nMajor events, {label}: {len(part):,}; median duration "
              f"{part['duration_hours'].median():.1f} h, median hours_to_90 "
              f"{part['hours_to_90'].median():.1f} h")
    over30 = major[major["duration_hours"] > 30 * 24]
    print(f"Major events over 30 days: {len(over30)} by duration, "
          f"{(major['hours_to_90'] > 30 * 24).sum()} by hours_to_90")

    print("\nCheck: Cheboygan, Otsego and Montmorency (Michigan), March 2025")
    mi = events[(events["state"] == "Michigan")
                & events["county"].isin(["Cheboygan", "Otsego", "Montmorency"])
                & (events["start"] >= "2025-03-01") & (events["start"] < "2025-04-01")]
    print(mi[show + ["censored", "start_censored"]]
          .round({"duration_hours": 1, "hours_to_90": 1}).to_string(index=False))
    # The late-March ice storm is each county's biggest March event; it should exceed 2 weeks
    # and be a major event.
    storm = mi.loc[mi.groupby("county")["peak_customers_out"].idxmax()]
    in_major = storm.merge(major, on=["fips_code", "start"]).shape[0] == len(storm)
    if len(storm) < 3 or (storm["duration_hours"] <= 14 * 24).any() or not in_major:
        print("  CHECK FAILED: expected each county's ice-storm event to last over two weeks"
              " and be a major event")
        return 1
    days = ", ".join(f"{r.county} {r.duration_hours / 24:.1f} days" for r in storm.itertuples())
    print(f"  OK: ice-storm events last more than two weeks ({days}), all major")
    return 0


if __name__ == "__main__":
    sys.exit(main())
