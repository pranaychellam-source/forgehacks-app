"""Hourly weather for every US county, 2014 to 2025, and the weather table the model learns from.

Source: ERA5, a record of past weather made by Europe's ECMWF, from Open-Meteo's open data on AWS
(s3://openmeteo, CC BY 4.0). Each file covers the whole world, so only the bytes for the US are
fetched. We keep the grid point (about 25 km apart) nearest each county's centre of population.
Alaska, Hawaii and Puerto Rico are left out.

Why not src/weather.py's way? Open-Meteo's archive API switches to another weather source in 2017,
so older and newer outages were measured differently, and its daily limit makes the whole US take
weeks. This takes about 10 minutes and uses one source for every year.

The features and the hours they cover are the same as in src/weather.py.

Run:  python -m src.weather_bulk     (fetches what is missing, writes data/processed/weather.parquet)
Needs about 2 GB in data/cache/era5/ and 6 GB of memory.
"""
import os
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from src.weather import HOURS_AFTER, HOURS_BEFORE, ICE_TEMP_HIGH, ICE_TEMP_LOW, SSL_CONTEXT, load_centres

MAJOR = Path("data/processed/major_events.parquet")
OUT = Path("data/processed/weather.parquet")
CACHE = Path("data/cache/era5")
SOURCE = "https://openmeteo.s3.amazonaws.com/data/copernicus_era5/"
SCALE = {"temperature_2m": 20, "precipitation": 10, "snowfall_water_equivalent": 10,
         "wind_gusts_10m": 10}                # stored as whole numbers: value times this
LEFT_OUT = ("02", "15", "72")                 # Alaska, Hawaii, Puerto Rico
FIRST = pd.Timestamp("2014-01-01")
END = pd.Timestamp("2026-01-22")
YEAR_FILES = range(2014, 2022)                # one file a year, then one every 21 days
CHUNK_HOURS, CHUNKS = 504, range(904, 975)    # counted from 1970; 904 starts Dec 23, 2021
SNOW_CM_PER_MM = 0.7                          # Open-Meteo's own rule for snowfall
MISSING = -30_000
PART = 8 << 20

NAMES = ["temp_min_c", "temp_mean_c", "rain_mm", "snowfall_cm", "gust_max_kmh", "ice_hours",
         "ice_rain_mm"]


def grid_points(centres=None):
    """One row per county: fips_code, and the row and column of its ERA5 grid point."""
    centres = centres or load_centres()
    c = pd.DataFrame([(f, *p) for f, p in sorted(centres.items()) if f[:2] not in LEFT_OUT],
                     columns=["fips_code", "lat", "lon"])
    c["row"] = ((c["lat"] + 90) * 4).round().astype(int)
    c["col"] = ((c["lon"] + 180) * 4).round().astype(int)
    return c


# ---------- fetching only the US part of each world file ----------

def fetch_bytes(url, start, end):
    for attempt in range(6):
        try:
            req = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end - 1}"})
            with urllib.request.urlopen(req, timeout=60, context=SSL_CONTEXT) as r:
                data = r.read()
            if len(data) == end - start:
                return data
        except (urllib.error.URLError, TimeoutError, ConnectionError, ssl.SSLError):
            pass
        time.sleep(1 + attempt)
    raise RuntimeError(f"could not fetch {url}")


def remote_files():
    """A file system for the omfiles reader that notes which bytes it asks for."""
    from fsspec.spec import AbstractFileSystem

    class Remote(AbstractFileSystem):
        cachable = False

        def __init__(self):
            super().__init__()
            self.asked = []

        def info(self, path, **_):
            req = urllib.request.Request(SOURCE + path, method="HEAD")
            with urllib.request.urlopen(req, timeout=60, context=SSL_CONTEXT) as r:
                return {"name": path, "size": int(r.headers["Content-Length"]), "type": "file"}

        def size(self, path):
            return self.info(path)["size"]

        def cat_file(self, path=None, start=None, end=None, **_):
            self.asked.append((start, end))
            return fetch_bytes(SOURCE + path, start, end)

    return Remote()


def fetch_file(variable, name, points, pool):
    """Cache one source file's hours for our counties: whole numbers, one row per county."""
    from omfiles import OmFileReader
    out = CACHE / f"{variable}_{name}.npy"
    if out.exists():
        return
    remote, path = remote_files(), f"{variable}/{name}.om"
    size = remote.size(path)
    reader = OmFileReader.from_fsspec(remote, path)
    # The world is stored row by row, so our rows sit together. Ask for the first and last point to
    # learn where they start and end; the index sits after all the data.
    remote.asked.clear()
    reader[int(points["row"].min()), 0:1, 0:1]
    index, first = remote.asked[0][0], remote.asked[-1][0]
    remote.asked.clear()
    reader[int(points["row"].max()), reader.shape[1] - 1:, reader.shape[2] - 1:]
    last = remote.asked[-1][1]
    ranges = [(a, min(a + PART, last)) for a in range(first, last, PART)]
    ranges += [(a, min(a + PART, size)) for a in range(min(index, remote.asked[0][0]) - 200_000, size, PART)]
    # A copy with only those bytes filled in, just long enough to read our points from it.
    copy = out.with_suffix(f".{threading.get_ident()}.om")
    try:
        with open(copy, "wb") as f:
            f.truncate(size)
            fd = f.fileno()
            list(pool.map(lambda r: os.pwrite(fd, fetch_bytes(SOURCE + path, *r), r[0]), ranges))
        local = OmFileReader.from_path(str(copy))
        rows = np.empty((len(points), local.shape[2]), "int16")
        for i, (r, c) in enumerate(zip(points["row"], points["col"])):
            v = local[int(r), int(c), :].ravel() * SCALE[variable]
            rows[i] = np.where(np.isnan(v), MISSING, np.round(v))
        local.close()
    finally:
        copy.unlink(missing_ok=True)
    tmp = out.with_suffix(".tmp.npy")
    np.save(tmp, rows)
    tmp.replace(out)                          # never leave half-written cache files


def source_files():
    """name -> first hour it holds."""
    return {**{f"year_{y}": pd.Timestamp(year=y, month=1, day=1) for y in YEAR_FILES},
            **{f"chunk_{k}": pd.Timestamp(0) + pd.Timedelta(hours=CHUNK_HOURS * k) for k in CHUNKS}}


def fetch_all(points):
    CACHE.mkdir(parents=True, exist_ok=True)
    jobs = [(v, n) for n in source_files() for v in SCALE]
    with ThreadPoolExecutor(32) as parts, ThreadPoolExecutor(3) as files:
        for i, _ in enumerate(files.map(lambda j: fetch_file(*j, points, parts), jobs), 1):
            if i % 40 == 0:
                print(f"  {i} of {len(jobs)} weather files", flush=True)


# ---------- features ----------

def hours_since_first(times):
    return ((pd.Series(times).dt.floor("h") - FIRST) // pd.Timedelta(hours=1)).to_numpy()


def hourly(variable, points):
    """(county, hour) array in the source's units, from the cache."""
    out = np.full((len(points), (END - FIRST) // pd.Timedelta(hours=1)), np.nan, "float32")
    for name, start in source_files().items():
        rows = np.load(CACHE / f"{variable}_{name}.npy")
        at = (start - FIRST) // pd.Timedelta(hours=1)
        rows = rows[:, max(0, -at):]
        out[:, max(0, at):max(0, at) + rows.shape[1]] = np.where(rows == MISSING, np.nan, rows)
    if np.isnan(out).any():
        raise RuntimeError(f"{variable}: some hours are missing")
    return out / np.float32(SCALE[variable])


def windows(values, county, hour, count, block=50_000):
    """Yields (rows, the 12 hours before, the 12 hours after) for blocks of moments. Hours are
    labelled by their end, so `hour`, the one the moment falls in, ended before it."""
    before = np.arange(1 - HOURS_BEFORE, 1)
    after = np.arange(1, HOURS_AFTER + 1)
    for s in range(0, count, block):
        q = slice(s, s + block)
        c, h = county[q, None], hour[q, None]
        yield q, values[c, h + before], values[c, h + after]


def weather_at(fips, times, points):
    """The model's weather features at each (county, moment). Same rules as src/weather.py."""
    county = pd.Series(np.arange(len(points)), index=points["fips_code"]).loc[fips].to_numpy()
    hour, n, f = hours_since_first(times), len(fips), {}

    def add(name, values, how):
        both = np.empty((2, n), "float32")
        for q, before, after in windows(values, county, hour, n):
            both[0, q], both[1, q] = how(before), how(after)
        f[name + "_before"], f[name + "_after"] = both

    temp = hourly("temperature_2m", points)
    add("temp_min_c", temp, lambda x: x.min(1))
    add("temp_mean_c", temp, lambda x: x.mean(1))
    icy = (temp >= ICE_TEMP_LOW) & (temp <= ICE_TEMP_HIGH)
    del temp
    add("gust_max_kmh", hourly("wind_gusts_10m", points) * np.float32(3.6), lambda x: x.max(1))  # m/s to km/h
    snow = hourly("snowfall_water_equivalent", points)
    add("snowfall_cm", snow, lambda x: x.sum(1) * SNOW_CM_PER_MM)
    rain = np.clip(hourly("precipitation", points) - snow, 0, None)
    del snow
    rain[rain < 0.05] = 0                     # the source keeps one decimal
    add("rain_mm", rain, lambda x: x.sum(1))
    rain *= icy
    add("ice_rain_mm", rain, lambda x: x.sum(1))
    add("ice_hours", rain, lambda x: (x > 0).sum(1))
    order = [n + s for s in ("_before", "_after") for n in NAMES]
    return pd.DataFrame(f)[order].round(2)


def main():
    points = grid_points()
    fetch_all(points)
    events = pd.read_parquet(MAJOR, columns=["fips_code", "start"])
    events = events[events["fips_code"].isin(points["fips_code"])].reset_index(drop=True)
    out = pd.concat([events, weather_at(events["fips_code"], events["start"], points)], axis=1)
    out.to_parquet(OUT, index=False)
    print(f"Wrote weather for {len(out):,} outages to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
