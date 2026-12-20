"""Turn EAGLE-I county outage snapshots into outage events.

EAGLE-I reports, every 15 minutes, how many customers are without power in each US county.
An outage event in one county:
  - starts at the first reading where customers out is above 1% of the county's customers;
  - ends once customers out stays under 0.1% for 2 hours, i.e. the next reading at or above
    0.1% comes 2 hours or more after the last one (or never comes).
The event's end time is its last reading at or above 0.1%.

Customer count per county: `total_customers` from the 2024 file, used for every year.

Run:  python -m src.events
Reads data/raw/, writes data/processed/events.parquet.
"""

import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

RAW = Path("data/raw")
OUT = Path("data/processed/events.parquet")

START_SHARE = 0.01     # event starts above 1% of customers out
END_SHARE = 0.001      # event ends once under 0.1% ...
END_QUIET = pd.Timedelta(hours=2)   # ... for 2 hours

CHUNK_ROWS = 2_000_000
COLUMNS = ["fips_code", "county", "state", "customers_out", "run_start_time"]


def year_sources(raw=RAW):
    """(year, opener) for each yearly file. 2014-2022 are inside one zip, 2024 is zipped,
    2025 is a plain CSV."""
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
    c25 = raw / "eaglei_outages_2025.csv"
    if c25.exists():
        sources.append((2025, lambda: open(c25, "rb")))
    return sources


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


def county_events(times, out, customers):
    """Find events in one county.

    times: sorted datetime64 array; out: customers out at each time (readings missing from
    the data count as zero, since rows with 0 out are dropped); customers: county customers.
    Returns a list of (start, end, peak).
    """
    start_level = START_SHARE * customers
    end_level = END_SHARE * customers
    quiet = np.timedelta64(END_QUIET)
    events = []
    in_event = False
    for t, v in zip(times, out):
        if v < end_level:
            continue                      # under 0.1%: counts as quiet
        if in_event and t - last_high >= quiet:
            events.append((start, last_high, peak))
            in_event = False
        if in_event:
            last_high = t
            peak = max(peak, v)
        elif v > start_level:
            in_event, start, last_high, peak = True, t, t, v
    if in_event:
        events.append((start, last_high, peak))
    return events


def find_events(df, customers):
    """df: rows with fips_code, county, state, customers_out, run_start_time (any order).
    customers: Series fips_code -> total_customers. Returns the events table."""
    df = df[df["fips_code"].isin(customers.index)]
    df = df.sort_values(["fips_code", "run_start_time"])
    rows = []
    for fips, g in df.groupby("fips_code", sort=False):
        found = county_events(g["run_start_time"].to_numpy(), g["customers_out"].to_numpy(),
                              customers[fips])
        county, state = g["county"].iloc[-1], g["state"].iloc[-1]
        for start, end, peak in found:
            rows.append((fips, county, state, start, end, peak))
    ev = pd.DataFrame(rows, columns=["fips_code", "county", "state", "start", "end",
                                     "peak_customers_out"])
    ev["start"] = pd.to_datetime(ev["start"])
    ev["end"] = pd.to_datetime(ev["end"])
    ev["duration_hours"] = (ev["end"] - ev["start"]).dt.total_seconds() / 3600
    ev["peak_customers_out"] = ev["peak_customers_out"].astype("int64")
    return ev[["fips_code", "county", "state", "start", "end", "duration_hours",
               "peak_customers_out"]]


def main():
    print("Reading customer counts from the 2024 file...")
    customers = load_customers()
    print(f"  {len(customers)} counties")

    kept = []
    dropped_counties = set()
    for year, opener in year_sources():
        n_pos = n_kept = 0
        for chunk in iter_year(opener):
            n_pos += len(chunk)
            known = chunk["fips_code"].isin(customers.index)
            dropped_counties.update(chunk.loc[~known, "fips_code"].unique())
            chunk = chunk[known]
            # Readings under 0.1% never affect an event, so drop them now to save memory.
            chunk = chunk[chunk["customers_out"]
                          >= END_SHARE * chunk["fips_code"].map(customers)]
            chunk["run_start_time"] = pd.to_datetime(chunk["run_start_time"])
            chunk["customers_out"] = chunk["customers_out"].astype("int64")
            n_kept += len(chunk)
            kept.append(chunk)
        print(f"  {year}: {n_pos:,} rows with customers out > 0, {n_kept:,} at or above 0.1%")

    if dropped_counties:
        print(f"  {len(dropped_counties)} county codes not in the 2024 file were skipped")

    # All years together, so an event running over New Year is not cut in two.
    events = find_events(pd.concat(kept, ignore_index=True), customers)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    events.to_parquet(OUT, index=False)
    print(f"\nWrote {len(events):,} events to {OUT}")

    print("\nEvents per year (by start):")
    print(events.groupby(events["start"].dt.year).size().to_string())

    pd.set_option("display.width", 200)
    show = ["county", "state", "start", "end", "duration_hours", "peak_customers_out"]
    print("\n10 longest events:")
    print(events.nlargest(10, "duration_hours")[show].round({"duration_hours": 1}).to_string(index=False))

    print("\nCheck: Cheboygan, Otsego and Montmorency (Michigan), March 2025")
    mi = events[(events["state"] == "Michigan")
                & events["county"].isin(["Cheboygan", "Otsego", "Montmorency"])
                & (events["start"] >= "2025-03-01") & (events["start"] < "2025-04-01")]
    print(mi[show].round({"duration_hours": 1}).to_string(index=False))
    # The late-March ice storm is each county's biggest March event; it should exceed 2 weeks.
    storm = mi.loc[mi.groupby("county")["peak_customers_out"].idxmax()]
    if len(storm) < 3 or (storm["duration_hours"] <= 14 * 24).any():
        print("  CHECK FAILED: expected each county's ice-storm event to last over two weeks")
        return 1
    days = ", ".join(f"{r.county} {r.duration_hours / 24:.1f} days" for r in storm.itertuples())
    print(f"  OK: ice-storm events last more than two weeks ({days})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
