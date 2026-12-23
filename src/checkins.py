"""The storm check-in table: what could be known at set moments during each major outage.

One row for each major outage and each of HOURS_SO_FAR it lasted past. A row holds only what
someone could look up at that moment:
  - hours_so_far: hours since the county's outage began (over 1% of its customers out)
  - out_now: share of the county's customers out in the latest reading, at most 15 minutes old
  - state_out: share of the state's customers out, from the last full hour before that moment
  - the weather 12 hours before and after that moment (live, the "after" part is a forecast)
and, to learn from, hours_left: how much longer the outage really lasted.

A family can read both customer counts off their power company's outage map or poweroutage.us.
Peak customers out is not used: someone who looks once does not know it.

Run:  python -m src.checkins     (after src.events and src.weather_bulk)
Writes data/processed/checkins.parquet (about a minute). It is committed, so anyone can rerun the model
without the raw files. To keep it small, it leaves out what load() can work out or look up again.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from src.events import load_customers

MAJOR = Path("data/processed/major_events.parquet")
READINGS = Path("data/cache/readings.parquet")
OUT = Path("data/processed/checkins.parquet")
HOURS_SO_FAR = (0, 1, 2, 3, 6, 9, 12, 18, 24, 36, 48, 72, 120, 168, 240, 336)
FRESH = pd.Timedelta(minutes=15)


def moments(events, hours=HOURS_SO_FAR):
    """One row per outage and moment it was still going. The start counts for every outage."""
    parts = [events[(events["duration_hours"] > h) | (h == 0)].assign(hours_so_far=h) for h in hours]
    d = pd.concat(parts, ignore_index=True)
    d["now"] = d["start"] + pd.to_timedelta(d["hours_so_far"], unit="h")
    d["hours_left"] = d["duration_hours"] - d["hours_so_far"]
    return d


def add_out_now(d, readings):
    """The county's latest reading at each moment. Rows without a fresh one are dropped: nobody
    could have looked that number up."""
    r = readings.rename(columns={"run_start_time": "read_at", "customers_out": "n"})
    r = r.astype({"read_at": d["now"].dtype}).sort_values("read_at")
    d = pd.merge_asof(d.sort_values("now"), r, left_on="now", right_on="read_at", by="fips_code",
                      tolerance=FRESH)
    d = d[d["n"].notna()]
    return d.assign(out_now=d["n"] / d["customers"]).drop(columns=["n", "read_at"])


def state_totals(readings, customers):
    """Customers out in each state at the end of each hour, as a share of the state's customers.
    Within an hour, a county counts with its last reading."""
    r = readings.assign(hour=readings["run_start_time"].dt.floor("h"))
    last = r.sort_values("run_start_time").drop_duplicates(["fips_code", "hour"], keep="last")
    code = last["fips_code"].str[:2]
    total = customers.groupby(customers.index.str[:2]).sum()
    out = last.groupby([code.rename("state_fips"), "hour"])["customers_out"].sum().reset_index()
    out["state_out"] = out["customers_out"] / out["state_fips"].map(total)
    return out.drop(columns="customers_out")


def add_state_out(d, totals):
    """The state's share at the last full hour before each moment (no readings means nobody out)."""
    d = d.assign(state_fips=d["fips_code"].str[:2],
                 hour=d["now"].dt.floor("h") - pd.Timedelta(hours=1))
    totals = totals.astype({"hour": d["hour"].dtype})
    d = d.merge(totals, on=["state_fips", "hour"], how="left", validate="m:1")
    return d.assign(state_out=d["state_out"].fillna(0.0)).drop(columns=["state_fips", "hour"])


def add_clock(d):
    now = d["now"]
    return d.assign(month=now.dt.month, hour=now.dt.hour, weekday=now.dt.day_of_week,   # GMT
                    year=d["start"].dt.year)


ORDER = ["start", "fips_code", "hours_so_far"]
FROM_EVENTS = ["county", "state", "duration_hours", "customers"]


def add_times(d):
    d["now"] = d["start"] + pd.to_timedelta(d["hours_so_far"], unit="h")
    d["hours_left"] = d["duration_hours"] - d["hours_so_far"]
    return add_clock(d)


def pack(d):
    """The table as saved: nothing that unpack can put back, and customers out as a whole number."""
    n = (d["out_now"] * d["customers"]).round().astype("int32")
    d = d.assign(customers_out=n, hours_so_far=d["hours_so_far"].astype("int16"))
    return d.drop(columns=["out_now", "now", "hours_left", "month", "hour", "weekday", "year",
                           *FROM_EVENTS]).sort_values(["fips_code", "start", "hours_so_far"])


def unpack(d, events):
    """Exactly the table pack was given, in the same order (the model's training depends on it)."""
    d = d.merge(events[["fips_code", "start", *FROM_EVENTS]], on=["fips_code", "start"], how="left",
                validate="m:1")
    if d["duration_hours"].isna().any():
        raise ValueError("checkins.parquet and major_events.parquet do not match: run src.checkins again")
    d["hours_so_far"] = d["hours_so_far"].astype("int64")
    d["out_now"] = d.pop("customers_out") / d["customers"]
    return add_times(d).sort_values(ORDER).reset_index(drop=True)


def load(path=OUT, events=MAJOR):
    return unpack(pd.read_parquet(path), pd.read_parquet(events))


def main():
    from src.weather_bulk import grid_points, weather_at
    points = grid_points()
    events = pd.read_parquet(MAJOR)
    events = events[events["fips_code"].isin(points["fips_code"])]
    readings = pd.read_parquet(READINGS)
    keep = ["fips_code", "county", "state", "start", "duration_hours", "customers"]
    d = add_out_now(moments(events[keep]), readings)
    d = add_state_out(d, state_totals(readings, load_customers()))
    del readings
    d = add_clock(d.merge(points[["fips_code", "lat", "lon"]], on="fips_code"))
    d = d.sort_values(ORDER).reset_index(drop=True)
    d = pd.concat([d, weather_at(d["fips_code"], d["now"], points)], axis=1)
    pack(d).to_parquet(OUT, index=False, compression="zstd", compression_level=19)
    print(f"Wrote {len(d):,} check-ins from {len(events):,} outages to {OUT}")
    print(d.groupby("hours_so_far").size().to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
